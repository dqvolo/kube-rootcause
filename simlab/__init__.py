"""simlab - separate failure-generation and scenario builder for the ShopStream demo platform."""
from .scenarios import SCENARIOS, build_scenario, generate_all

__all__ = ["SCENARIOS", "build_scenario", "generate_all"]
