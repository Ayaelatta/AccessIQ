# Archived preliminary evaluation (19 December 2026)

The frozen v0.6 pilot used three distinct guidance snapshots, each processed with a retrieval-assisted and a direct full-document approach using the same provider/model/prompt per matched pair. TA875 was development-only. Select the first successful matching run, not the best-performing output. Seven development runs and one later duplicate direct run were excluded. The six selected runs are captured by run ID prefixes:

| Appraisal | RAG | Direct |
| --- | --- | --- |
| TA664 | 621f63899315 | 9fe58478a67f |
| TA1026 | 4514976cd033 | 41db6e38a8b6 |
| TA924 | 4bfdcea7138f | 9feeb0c2c37d |

Reference preparation, source review and scoring were AI-assisted. Strict correctness includes material context and completeness; cited information can be supported but incomplete. Citation support excludes not-reported outputs. Second-model review agreed on all 13 correctness decisions and 12 citation-support decisions. The one disagreement concerned a broad scenario interpretation rather than the literal monetary amounts. Original primary scores were retained.

The post-pilot v0.7 changes use observed holdout errors as development feedback. These three appraisals therefore cannot be treated as unseen tests of v0.7. Future work must freeze v0.7 and use new unseen sources, with independent human review if possible. Automated tests do not measure extraction accuracy.
