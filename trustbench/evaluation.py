"""Versioned evaluation protocols shared by the CLI and offline replay."""

from .grounded import score_grounded
from .scorer import score_response

PROTOCOLS = {"legacy": score_response, "grounded-v1": score_grounded}
DEFAULT_PROTOCOL = "grounded-v1"
