# Design

The game is the slow part: its main thread runs near its limit, and every question
takes time from it. The rest follows from that.

| File | Does |
| --- | --- |
| `windows.py` | finds the game, checks who is on the pipe, moves messages, keeps the grant |
| `protocol.py` | the game's JSON-RPC, over any channel |
| `access.py` | scopes, pairing and the grant |
| `gateway.py` | the only way to read or act; everything below uses it |
| `automation.py` and the other features | what the player sees |
| `web.py`, `host.py` | plug the features into one local server |

Rules:

- **Read only what someone is looking at or an enabled switch needs.** There is no
  fixed sampling, and the command catalogue is never downloaded.
- **Ask once.** The same question asked twice at the same time is one message, unless
  an action went out in between: the answer could be from before it.
- **Slow must not hold fast.** Each scope has its own connection and recipes have
  another. The game may still pause everything while it works on a job.
- **Never repeat an action.** After a timeout it may have been applied: read, then
  decide. Reads are repeated once.
- **Only the game gets the token.** The pipe's owner is checked before every connection.
- **The server answers this computer only**, and changes need a header that other
  pages cannot send.

An autopilot is left out on purpose. If one is added, it should be another program
we talk to, not a part of this one.
