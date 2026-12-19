"""Settings package split into development and production modules.

Use ``cdsm.settings.development`` locally and ``cdsm.settings.production`` on
servers. This package intentionally contains no settings so importing a
submodule never has import-order side effects.
"""
