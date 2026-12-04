# Repository scope after consolidation

The user explicitly moved runtime/security implementation to ai-security-architecture/nemoclaw-runtime. This main branch now retains public documents; langsmith-evaluation is the standalone evaluation branch. Do not recreate the completed T6–T22 roadmap or restore runtime folders here as a side effect of old task notes.

- Preserve existing documents and historical implementation evidence; final implementation summaries exclude design proposals.
- Before removing branches, verify the archived exact SHA and obtain explicit deletion authorization under CLAUDE.md.
- Documentation validation: python scripts/check_repository.py.
- On langsmith-evaluation: pip install -e '.[dev]', ruff check ., mypy langsmith_eval, pytest -q, and the offline CLI demo. Tests must not call external services/models or import the security runtime.
- Never copy private design source, keys, raw reports, journals or user stash contents into this public repository.
- Git changes follow branch → PR → checks → merge. Preserve history; no rebase or force-update of existing branches.
