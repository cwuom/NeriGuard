"""Why a run of the tests ended without telling anything, when the reason is not in the change."""

import re


STOPPED = 124
NO_START, HUNG, CRASHED = "could not be started", "did not end in time", "crashed"
# The tests of a fix may well do this without the fix
MAY_BE_THE_ERROR = HUNG, CRASHED
# HUP, INT, KILL and TERM come from somebody else; a process sends itself the others
FROM_OUTSIDE, FROM_ITSELF = {1, 2, 9, 15}, {3, 4, 6, 7, 8, 10, 11}
NETWORK = re.compile(
    r"\b(?:connect(?:ion)?|read) timed out|\bconnection (?:refused|reset|aborted)|remote host terminated the handshake|premature end of content-length|"
    r"\b(?:unknownhost|noroutetohost|sockettimeout|connecttimeout|sslhandshake|nohttpresponse)exception|received status code (?:408|429|5\d\d)|"
    r"\b(?:ENOTFOUND|EAI_AGAIN|ECONNREFUSED|ECONNRESET|ETIMEDOUT|ENETUNREACH)\b|\bno such host|\bi/o timeout|TLS handshake timeout|network is unreachable|"
    r"temporary failure in name resolution|name or service not known|nodename nor servname|could not resolve host|failed to establish a new connection", re.I)
# A server that the tests start themselves is no network
LOCAL = re.compile(r"\blocalhost\b|\b127\.\d+\.\d+\.\d+|::1\b|\b0\.0\.0\.0\b", re.I)
DISK = re.compile(r"no space left on device|\bENOSPC\b|not enough space on the disk|disk quota exceeded", re.I)
MEMORY = re.compile(r"\bOutOfMemoryError\b|java heap space|\bGC overhead limit|heap out of memory|cannot allocate memory|insufficient memory for the java|jvm garbage collector thrashing", re.I)
DAEMON = re.compile(r"\bdaemon (?:has )?(?:disappeared|been stopped)", re.I)
WORKER = re.compile(r"finished with non-zero exit value (\d+)")
MISSING_TOOL = re.compile(r"No module named '?pytest\b|: command not found$|: Permission denied$", re.MULTILINE)
EXPLANATION = re.compile(r"^(?:\* What went wrong:|FAILURE: Build (?:failed|completed))", re.MULTILINE)


def ended_by(code):
    """Return what a signal did to a process, or "". A shell adds 128 to the number of the signal."""
    number = -code if code < 0 else code - 128
    return "was killed" if number in FROM_OUTSIDE else CRASHED if number in FROM_ITSELF else ""


def interruption(code, output):
    """Return why a command that gave no full answer ended, when the reason lies outside of what it should run, or ""."""
    if code == STOPPED:
        return HUNG
    if code in (126, 127):
        return NO_START
    if ended_by(code):
        return ended_by(code)
    # A test may print any error; what counts is the explanation at the end, and Gradle has one with a heading
    heading = EXPLANATION.search(output)
    said = output[heading.start():] if heading else "\n".join(output.splitlines()[-30:])
    if any(NETWORK.search(line) and not LOCAL.search(line) for line in said.splitlines()):
        return "lost the network"
    if DISK.search(said):
        return "ran out of disk space"
    if MEMORY.search(said):
        return "ran out of memory"
    if DAEMON.search(said):
        return "was killed"
    if MISSING_TOOL.search(said):
        return NO_START
    return next(filter(None, (ended_by(int(number)) for number in WORKER.findall(said))), "")
