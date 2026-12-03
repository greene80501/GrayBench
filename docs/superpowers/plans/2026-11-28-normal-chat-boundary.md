# Chat extraction for normal-suite body boundaries

- Reproduce the leading-newline sensitivity on all pinned normal tasks. Record the exact dataset and engine source, and compare the original and first-newline-removed canonical suffixes without judging model responses.
- Add an independently selectable chat extraction policy. Extend the existing v3 fence rules with one line-boundary rule for indented normal-suite body completions. Preserve existing valid joins, exact native suffix behavior, candidate indentation and public prompt bytes.
- Verify that alternate blocks, invalid source and standalone hard answers receive the existing treatment. Test raw and fenced forms and verify the new policy identity through campaign planning and reconstruction.
- Replay the pinned normal canonical suffixes under the new version. Preserve evidence of the inserted separator and keep this formatting diagnostic separate from model scores.
