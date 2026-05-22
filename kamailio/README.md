## Kamailio Foundation Notes

This directory keeps the working Kamailio baseline for the standalone VoIP
platform example:

- `kamailio.cfg` remains the top-level routing entrypoint with `request_route` visible.
- `config/*.cfg` holds grouped include files for modules, registration flow, outbound routing, and dialog/media handling.
- `kamailio-entrypoint.sh` applies runtime defaults, renders placeholders,
  validates the rendered config, and starts Kamailio.

### Local Topology

The config is intentionally single-node: one Kamailio instance, one RTPengine,
and one FreeSWITCH target at `sip:freeswitch:5080`. Registrations and dialogs
are stored in memory, calls to `7000` route to FreeSWITCH, and calls to
unregistered peers fail immediately with `480`.

There is no Kamailio database in this baseline. Restarting Kamailio clears
registrations and active dialog state, which keeps the local setup simple and
avoids `kamdbctl` bootstrap.
