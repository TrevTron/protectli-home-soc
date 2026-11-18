# What happened to the two connections?

**F05.** The firewall recorded a block on attempt 1 at 11:05:00 UTC. The ten other matching entries at that time still belong to attempt 1. The client supplied no result for it, so its experience stays unknown. Attempt 2 was allowed eleven seconds later. The client’s success receipt matches that retry, including UDP and the ports 43005 and 3478. **The retry worked for this recorded attempt.**

**F07.** The firewall recorded traffic to port 3478. The client’s success receipt describes traffic to port 443. The time and attempt ID agree, but those are different connections. **The outcome on port 3478 is unknown.**

These are constructed practice records. [Return to the quickstart and the original evidence](QUICKSTART.md#try-one-alert-before-installing-anything).
