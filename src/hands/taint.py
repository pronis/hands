"""The taint stamped on anything read off the screen.

Spec 3b: a screenshot carries whatever an attacker put on a webpage, so it is
EXTERNAL at the door. A constant, never read off a request, so no caller can
ask for less.
"""

TAINT = "EXTERNAL"
