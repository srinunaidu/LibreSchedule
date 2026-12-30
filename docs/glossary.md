# Glossary

This is a starter glossary for the MVP. Module Champions and domain experts refine these definitions as workflows are documented; a recurring question should become an entry here. Terms that describe an open decision are marked as proposed in [docs/plan/02-open-decisions.md](plan/02-open-decisions.md).

| Term | Definition |
|---|---|
| Associate | A salaried worker scheduled on fixed shifts; the person who uses ESS. No pay data is stored. |
| Admin | The system role responsible for installation-level setup, users, settings, backup and restore, and the update check. |
| Analyst | The system role that builds and publishes schedules, runs forecasts, manages imports, and handles operational approvals. |
| ESS | Employee Self-Service: the associate-facing role and interface for viewing the published schedule, managing availability, requesting time off, and requesting swaps. |
| Site | A workplace with its own time zone, teams, and calendar. |
| Team | A group of associates within one site; a main planning unit for demand and schedules. |
| Job role | The type of work an associate is assigned to do; demand is planned per job role. |
| Skill | A capability an associate can hold and a shift template can require. |
| Shift block | A named part of the day at a site, such as AM, PM, or Night, used to group demand and shifts. |
| Shift template | A reusable shift at a site with start and end times, duration, break, optional required skill, and whether it crosses midnight. |
| Shift pattern | A repeating cycle of shift templates and off days, typically over 1–8 weeks, for a site and optionally a team. |
| Pattern assignment | An effective-dated period during which an associate follows a shift pattern. |
| Demand | The required headcount for a team, job role, and shift block on a given date. |
| Forecast | A predicted headcount for the same team × job role × shift block × date grain, with a range and accuracy measures. |
| Coverage | How far the schedule meets demand: scheduled headcount compared with required headcount. |
| Schedule (draft, published, archived) | A site's ISO-week plan and its lifecycle: draft is editable and hidden from ESS; published is frozen and visible to associates; archived is superseded history. |
| Open shift | A required shift slot that the schedule has not assigned to an associate. |
| Swap | A request to exchange shifts between associates. |
| Giveaway | A request to hand a shift to another associate without receiving a shift in return. |
| Time-off request | An associate's request for a full or partial day off; approved time off blocks scheduling. |
| Overtime (hours only) | Hours above the configured weekly threshold (starter default: contracted weekly hours); no pay is calculated. |
| Fixed shift | A shift with a preset start and end time, as opposed to flexible or variable-hours scheduling. |
