"""
snapd package

Snapd is the on-demand recorder that mirrors crashd's evidence bundle, but it
triggers when the driver presses the alternate button (altButton2). This module
currently provides a lightweight daemon that listens for the button events and
logs triggers; the full video capture path will reuse crashd's helpers.
"""
