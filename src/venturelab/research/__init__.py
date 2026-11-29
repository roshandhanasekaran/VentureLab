"""Permitted research collection for VentureLab.

Live network calls stay off unless ``VENTURELAB_RESEARCH_LIVE`` is true.
This package does not modify workflow, review or finance modules. It calls
their public functions and stores its own ``rs_`` records.
"""
