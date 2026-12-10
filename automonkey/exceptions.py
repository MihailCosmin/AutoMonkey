class AutoMonkeyNoAction(Exception):
    """
    AutoMonkey chain function will raise this Exception if no valid action exists
    in an automation step of the chain sequence.
    """
    def __init__(self, message):
        super().__init__(f"The provided action is not supported: {message}")


class AutoMonkeyNoTarget(Exception):
    """
    AutoMonkey chain function will raise this Exception if no valid target exists
    in an automation step of the chain sequence.
    """
    def __init__(self, message):
        super().__init__(f"The provided target is not supported: {message}")


class AutoMonkeyTextNotFound(Exception):
    """
    A text action (click_text, wait_text, find_text, ...) did not find its text on screen
    within the timeout (or, for waitwhile_text, the text did not go away).
    """
    def __init__(self, message):
        super().__init__(message)


class AutoMonkeyTimeout(TimeoutError):
    """
    An image wait (waituntil, waitwhile, or the wait for an image target in chain) or a
    control wait did not finish within its timeout.
    """


class AutoMonkeyCancelled(Exception):
    """
    A wait was cancelled by the caller through its `cancel` threading.Event (or callable),
    for example when a GUI user presses Stop.
    """
