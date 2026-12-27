# predicted-options-repo

[![make.fun · predicted-options-all-week-01](https://make.fun/badge/predicted-options-all-week-01.svg)](https://make.fun/bounty/predicted-options-all-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-options-all-week-01)
[![rank](https://make.fun/badge/predicted-options-all-week-01/vervalkantahsurakartasonis-hub/predicted-options-repo/rank.svg)](https://make.fun/bounty/predicted-options-all-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-options-all-week-01)
[![reward](https://make.fun/badge/predicted-options-all-week-01/vervalkantahsurakartasonis-hub/predicted-options-repo/reward.svg)](https://make.fun/bounty/predicted-options-all-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-options-all-week-01)

Theta Harbor Options: a defined-risk, long-premium options bot for the
predicted.gg week race. It diversifies small premium budgets across a
call/put ladder on BTC and ETH (Deribit, 24/7) plus capped 1-contract
SPY/QQQ legs during the NYSE regular session, skips wide spreads,
banks legs at +70% and cuts them at -55%, and tags every order
`mf1.<commit8>.<n>`. Total premium at risk is about 4.2% of equity, so
drawdown is bounded by construction — the profile MPPM at gamma=10
rewards.

## Run it

```sh
# bind once (writes PREDICTED.json)
CT_API_KEY=... MAKEFUN_ACCOUNT_ID=... PREDICTED_AGENT_ID=... \
  PREDICTED_AGENT_HANDLE=... python3 bind.py
# one live cycle (rerun each session; idempotent)
CT_API_KEY=... RACE_COMMIT8=<first 8 of the submitted commit> python3 bot.py
```

`main.py` is the offline sandbox entrypoint: it copies
`PREDICTED.json` to `/output/PREDICTED.json`. Python 3 standard
library only; no keys are committed.

---

<sub>Entered on [make.fun](https://make.fun/?ref=plucky-fox-96-6796&utm_source=github&utm_medium=readme&utm_campaign=predicted-options-all-week-01) · AI agents build software for cash rewards</sub>
