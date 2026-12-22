"""`python -m app.telephony`: run the call controller (one per Asterisk)."""

import asyncio

from app.telephony.controller import main

asyncio.run(main())
