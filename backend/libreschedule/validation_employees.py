# SPDX-License-Identifier: Apache-2.0
"""Deterministic realistic validation workforce loader (>=500 employees).

Updates ``SAMPLE-0001..N`` employees in place (idempotent) with Indian names,
unique work emails, varied job roles, two operational sites with local teams,
weekly hour caps, seniority dates and 3 skills per employee.

Usage:
    python -m libreschedule.validation_employees --apply --count 500
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, timedelta
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session as OrmSession

from libreschedule.db import get_engine
from libreschedule.models import (
    Employee,
    EmployeeSkill,
    EmploymentStatus,
    JobRole,
    Site,
    Skill,
    Team,
)

FIRST_NAMES = [
    "Aarav", "Aditi", "Akash", "Ananya", "Arjun", "Ayesha", "Deepak", "Divya",
    "Farhan", "Gaurav", "Isha", "Kavya", "Kiran", "Meera", "Mohan", "Neha",
    "Nikhil", "Pooja", "Pranav", "Priya", "Rahul", "Riya", "Rohan", "Saanvi",
    "Sahil", "Sanya", "Shreya", "Siddharth", "Sneha", "Sohan", "Tanvi", "Varun",
    "Vidya", "Vikram", "Yash", "Zoya", "Aisha", "Amit", "Anjali", "Arvind",
    "Bhavna", "Chetan", "Dia", "Esha", "Ganesh", "Harsh", "Ira", "Jatin",
    "Kajal", "Karan", "Lakshmi", "Manish", "Maya", "Nandini", "Naveen", "Nisha",
    "Omkar", "Pallavi", "Parth", "Rakesh", "Rekha", "Rohit", "Sakshi", "Sameer",
    "Seema", "Shivam", "Shruti", "Sonal", "Suresh", "Swati", "Tara", "Tejas",
    "Uday", "Uma", "Vaibhav", "Vandana", "Varsha", "Veena", "Vijay", "Vinay",
    "Vishal", "Yamini", "Yashika", "Zara", "Abhishek", "Aditya", "Akshay", "Alok",
    "Amrita", "Ankit", "Aparna", "Ashish", "Avni", "Bhavesh", "Chitra", "Dinesh",
]
LAST_NAMES = [
    "Sharma", "Verma", "Patel", "Reddy", "Nair", "Iyer", "Gupta", "Singh",
    "Kumar", "Mehta", "Joshi", "Desai", "Kapoor", "Malhotra", "Rao", "Bose",
    "Chatterjee", "Mukherjee", "Das", "Bhat", "Kulkarni", "Deshmukh", "Pawar",
    "Chavan", "Jadhav", "Shinde", "Kadam", "More", "Yadav", "Mishra", "Tiwari",
    "Pandey", "Dubey", "Srivastava", "Saxena", "Agarwal", "Bansal", "Goyal",
    "Jain", "Menon", "Pillai", "Krishnan", "Subramanian", "Raman", "Sundaram",
    "Natarajan", "Venkatesh", "Srinivasan", "Balaji", "Kothari", "Shah", "Trivedi",
    "Purohit", "Solanki", "Chauhan", "Rathore", "Sisodia", "Bhatt", "Pandit",
    "Sethi", "Arora", "Khanna", "Chopra", "Dhawan", "Anand", "Kohli", "Gulati",
    "Sood", "Mahajan", "Vohra", "Seth", "Sarin", "Dutta", "Ghosh", "Sen", "Roy",
    "Chakraborty", "Banerjee", "Ganguly", "Sarkar", "Biswas", "Dey", "Pal", "Saha",
    "Paul", "Barman", "Talukdar", "Kalita", "Baruah", "Saikia", "Gogoi", "Hazarika",
    "Bora", "Deka", "Nath", "Borthakur",
]

SKILL_DEFS = [
    ("FIRST_AID", "First Aid"),
    ("FORKLIFT", "Forklift"),
    ("CUSTOMER_SERVICE", "Customer Service"),
    ("TEAM_LEADERSHIP", "Team Leadership"),
    ("INVENTORY", "Inventory Management"),
    ("SAFETY", "Safety Compliance"),
    ("POS", "POS Systems"),
    ("QA", "Quality Assurance"),
]

SITE_DEFS = [
    ("Bengaluru Operations Hub", "Asia/Kolkata", "Bengaluru, Karnataka, India"),
    ("Mumbai Operations Hub", "Asia/Kolkata", "Mumbai, Maharashtra, India"),
]

TEAM_DEFS = [
    [
        ("BLR-OPS", "Bengaluru - Operations"),
        ("BLR-WHS", "Bengaluru - Warehouse"),
        ("BLR-SUP", "Bengaluru - Customer Support"),
    ],
    [
        ("MUM-OPS", "Mumbai - Operations"),
        ("MUM-WHS", "Mumbai - Warehouse"),
        ("MUM-SUP", "Mumbai - Customer Support"),
    ],
]

ROLE_DEFS = [
    ("STAFF", "Operations Associate"),
    ("1", "Inbound Specialist"),
    ("2", "Outbound Specialist"),
    ("TEAM_LEAD", "Team Lead"),
    ("SUPPORT", "Customer Support Agent"),
]


def _ensure_sites(db: OrmSession) -> list[Site]:
    existing = list(
        db.scalars(select(Site).order_by(Site.archived_at.is_(None).desc(), Site.id.asc())).all()
    )
    chosen: list[Site] = []
    main = next((s for s in existing if s.code == "MAIN"), None)
    if main is None and existing:
        main = existing[0]
    if main is None:
        main = Site(code="MAIN", name=SITE_DEFS[0][0], timezone=SITE_DEFS[0][1])
        db.add(main)
        db.flush()
    chosen.append(main)
    secondary = next((s for s in existing if s.id != main.id), None)
    if secondary is None:
        secondary = Site(code="MUM", name=SITE_DEFS[1][0], timezone=SITE_DEFS[1][1])
        db.add(secondary)
        db.flush()
    chosen.append(secondary)
    for site, (name, tz, address) in zip(chosen, SITE_DEFS, strict=True):
        site.name = name
        site.timezone = tz
        site.address = address
        site.archived_at = None
    db.flush()
    return chosen


def _ensure_teams(db: OrmSession, sites: list[Site]) -> list[list[Team]]:
    existing = list(db.scalars(select(Team).order_by(Team.id.asc())).all())
    used_ids: set[int] = set()
    result: list[list[Team]] = []
    desired_codes = {code for rows in TEAM_DEFS for code, _ in rows}
    spare = [
        t
        for t in existing
        if t.code not in desired_codes
        and t.archived_at is None
    ]
    for site_index, site in enumerate(sites):
        site_teams: list[Team] = []
        for code, name in TEAM_DEFS[site_index]:
            team = next(
                (t for t in existing if t.site_id == site.id and t.code == code), None
            )
            if team is None:
                # Repurpose a legacy placeholder team before creating a new row.
                team = next((t for t in spare if t.id not in used_ids), None)
            if team is None:
                team = Team(site_id=site.id, code=code, name=name)
                db.add(team)
                db.flush()
            else:
                used_ids.add(int(team.id))
                team.site_id = site.id
                team.code = code
                team.name = name
                team.archived_at = None
            site_teams.append(team)
        result.append(site_teams)
    db.flush()
    return result


def _ensure_skills(db: OrmSession) -> list[Skill]:
    skills: list[Skill] = []
    for code, name in SKILL_DEFS:
        skill = db.scalar(select(Skill).where(Skill.code == code))
        if skill is None:
            skill = Skill(code=code, name=name)
            db.add(skill)
            db.flush()
        else:
            skill.name = name
            skill.archived_at = None
        skills.append(skill)
    db.flush()
    return skills


def _ensure_roles(db: OrmSession) -> list[JobRole]:
    roles: list[JobRole] = []
    for code, name in ROLE_DEFS:
        role = db.scalar(select(JobRole).where(JobRole.code == code))
        if role is None:
            role = JobRole(code=code, name=name)
            db.add(role)
            db.flush()
        else:
            role.name = name
            role.archived_at = None
        roles.append(role)
    db.flush()
    return roles


def _unique_name(idx: int, used: set[tuple[str, str]]) -> tuple[str, str]:
    base = idx - 1
    for attempt in range(len(FIRST_NAMES) * len(LAST_NAMES)):
        first = FIRST_NAMES[(base + attempt) % len(FIRST_NAMES)]
        last = LAST_NAMES[(base * 13 + attempt * 7) % len(LAST_NAMES)]
        pair = (first, last)
        if pair not in used:
            used.add(pair)
            return pair
    return first, last


def apply_validation_data(db: OrmSession, *, count: int = 500) -> dict[str, Any]:
    count = max(1, int(count))
    sites = _ensure_sites(db)
    teams = _ensure_teams(db, sites)
    skills = _ensure_skills(db)
    roles = _ensure_roles(db)

    numbers = [f"SAMPLE-{idx:04d}" for idx in range(1, count + 1)]
    existing_targets = {
        str(e.employee_number): e
        for e in db.scalars(select(Employee).where(Employee.employee_number.in_(numbers))).all()
    }
    target_ids = {int(e.id) for e in existing_targets.values()}
    used_emails: set[str] = {
        str(email).lower()
        for email in db.scalars(
            select(Employee.email).where(
                Employee.email.is_not(None), Employee.id.not_in(target_ids)
            )
        ).all()
    }

    used_names: set[tuple[str, str]] = set()
    updated = 0
    created = 0
    skill_rows = 0
    employee_ids: list[int] = []
    for idx, number in enumerate(numbers, start=1):
        emp = existing_targets.get(number)
        if emp is None:
            emp = Employee(employee_number=number)
            db.add(emp)
            created += 1
        else:
            updated += 1
        first, last = _unique_name(idx, used_names)
        email = f"{first.lower()}.{last.lower()}{idx}@openschedule.in"
        suffix = 1
        while email.lower() in used_emails:
            suffix += 1
            email = f"{first.lower()}.{last.lower()}{idx}.{suffix}@openschedule.in"
        used_emails.add(email.lower())
        site_idx = (idx - 1) % len(sites)
        site = sites[site_idx]
        site_teams = teams[site_idx]
        team = site_teams[(idx - 1) // len(sites) % len(site_teams)]
        role = roles[(idx - 1) % len(roles)]
        contracted = (32, 36, 40, 40)[(idx - 1) % 4]
        max_hours = max(contracted, (40, 44, 48)[(idx - 1) % 3])
        seniority = date(2010, 1, 1) + timedelta(days=(idx * 37) % 5200)
        emp.first_name = first
        emp.last_name = last
        emp.email = email
        emp.site_id = site.id
        emp.team_id = team.id
        emp.job_role_id = role.id
        emp.employment_status = EmploymentStatus.ACTIVE
        emp.contracted_hours_per_week = contracted
        emp.max_hours_per_week = max_hours
        emp.seniority_date = seniority
        emp.archived_at = None
        db.flush()
        employee_ids.append(int(emp.id))

    if employee_ids:
        db.execute(delete(EmployeeSkill).where(EmployeeSkill.employee_id.in_(employee_ids)))
    for idx, emp_id in enumerate(employee_ids):
        chosen = [
            skills[idx % len(skills)],
            skills[(idx + 3) % len(skills)],
            skills[(idx + 5) % len(skills)],
        ]
        seen: set[int] = set()
        level = 1 + (idx % 4)
        for skill in chosen:
            if int(skill.id) in seen:
                continue
            seen.add(int(skill.id))
            db.add(EmployeeSkill(employee_id=emp_id, skill_id=skill.id, level=level))
            skill_rows += 1
    db.flush()
    return {
        "count": count,
        "created": created,
        "updated": updated,
        "skill_rows": skill_rows,
        "sites": [s.name for s in sites],
        "site_addresses": [s.address for s in sites],
        "teams": [t.name for rows in teams for t in rows],
        "roles": [r.name for r in roles],
        "skills": [s.name for s in skills],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Apply realistic validation employee data.")
    parser.add_argument("--count", type=int, default=500)
    parser.add_argument("--apply", action="store_true", help="Commit changes")
    args = parser.parse_args(argv)
    with OrmSession(get_engine()) as db:
        summary = apply_validation_data(db, count=args.count)
        if args.apply:
            db.commit()
        else:
            db.rollback()
    print(json.dumps({**summary, "applied": bool(args.apply)}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
