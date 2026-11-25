## what changes

<!-- in plain words: what someone using waffled will see or get differently -->

## why

<!-- pavan's words, or the issue this closes: closes #... -->

## zone

<!-- add the matching label too. the zone check reads the label, not this box. -->
- [ ] green: looks, wording or flow only. ships after checks pass and pavan approves
- [ ] red: touches the database, extension capture, sign-in, connections, the check engine, security or hosting. pavan approves after reading the risk note below

## risk note (red only)

<!-- what could break, who would notice, how to undo it -->


## screenshots

<!-- before and after, for anything visible -->

## checks

- [ ] `pytest -q` passes
- [ ] AI code review run on the diff, findings handled
- [ ] tried on http://127.0.0.1:8321 with a test account
