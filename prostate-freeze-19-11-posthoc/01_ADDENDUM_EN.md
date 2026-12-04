# Dated addendum — 4 December 2026, precision against ourselves

The cover note (`00_COVER_EN.md`) and our comment of 21:27 UTC say that on 2 December we "ran the
prostate dossier and produced results". That is true but incomplete, and the incomplete version
overstates what the frozen corpus binds. Measured correction:

1. **The 2 December run did not use this frozen corpus.** Its recorded configuration digest is
   `fd1a5a9553e99b5c7ece3f5eb89139647a0789ce64083dd7df1aac357e2612cf`
   (`configs/prostate_live_final.json` as recorded in the run's own gate), producing **18 structures
   and 12 dossiers**. The object frozen here is `14_КОРПУС_ПРОСТАТА.json`, **30 candidates**,
   SHA-256 `dc921c8b7efc6d07c602be16f9035f71923a0cb734eaba1ce6da4672a6f496ae`.
2. **The frozen 30-candidate corpus has never been run.** No results of it exist on our side.
   Therefore `dc921c8b…` binds the construction only, and binds none of the results we hold.
3. **The precise form of our miss.** You asked for the digest before any results exist. Prostate
   results from a *different* configuration were produced on 2 December while you still had not
   received the digest. The delivery is post-hoc; the frozen corpus itself is unrun. Both halves
   of that sentence should travel together, and the cover's shorter phrasing is corrected here
   rather than rewritten in place.
4. **The AK-MASTER rows in the inventory refer to the copies delivered on 16 November**
   (`ak-master-dossier/`, commit `929b49a`). Re-measured in our working tree on 4 December:
   `AK_MASTER_PASSPORT.md` still matches (11,179 bytes, `d114fcb83e67cb49…`), while
   `AK_MASTER_РЕЕСТР_ПО_МОДУЛЯМ.md` now measures **355,531 bytes, `e35cfe1733ec43c0…`**, against
   355,632 bytes / `406ef80b4c3a274b…` pinned in the inventory. The delivered folder is the
   16 November snapshot and is unchanged; the drift is in our working tree, and we name it so
   your verification does not produce a false alarm against the wrong copy.

Nothing in this addendum changes the frozen files. The corpus, the instruments, the digest and
its 19 November correction are byte-identical to what was pinned.

Denis