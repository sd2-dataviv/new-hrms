"""Naukrigulf (UAE / KSA / Gulf): as Naukri, by the client's Naukrigulf account and API key."""
from app.services.job_connectors.naukri import Naukri


class Naukrigulf(Naukri):
    name = "naukrigulf"
    label = "Naukrigulf"
