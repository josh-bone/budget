class InvalidDataError(Exception):
    pass


class ConfigError(Exception):
    pass


class SimpleFINError(Exception):
    """An error communicating with SimpleFIN, without credential-bearing URLs."""
