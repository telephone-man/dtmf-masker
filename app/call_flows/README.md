# Call flows

This baseline app mirrors the structure of the larger example without carrying
over its Management API integrations.

- `router.py` owns call-flow registration and dispatch.
- `core/` contains the small shared session scaffold.
- `flows/` contains concrete call flows.
- `utils/` contains reusable FreeSWITCH command helpers.

The only shipped flow is `diagnostics`. It exposes local demo numbers for echo
and forced SIP errors so FreeSWITCH instructions stay centralised in this ESL
app rather than embedded directly in the XML dialplan.
