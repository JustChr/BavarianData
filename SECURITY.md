# Security policy

## Supported versions

Only the latest stable release gets security fixes. Betas are fixed by the
next beta or stable.

## Reporting a vulnerability

Please don't open a public issue or discussion. Report it privately instead:
on the repository's **Security** tab, choose **Report a vulnerability**. Only
the maintainer sees the report.

Leave out your VIN, GPS positions, tokens and client ID. If a diagnostics file
or a capture helps, redact it first (`tools/anonymize_capture.py` does that for
stream captures).

You can expect a first answer within a few days. A confirmed issue is fixed in
a release, and the changelog credits you unless you'd rather it didn't.

## Scope

BavarianData is read-only: BMW CarData cannot command the car. What it does
hold is your BMW tokens (in Home Assistant's config entry), your car's data and
its history, and, if you turn them on, the keys for ABRP and Spritmonitor.
Anything that could leak these, or let someone outside your Home Assistant
reach them, is in scope. Bugs in BMW's own services are not; report those to
BMW.
