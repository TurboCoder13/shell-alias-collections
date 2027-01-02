# GitHub Actions Workflows

## Workflow overview

| Workflow                          | Trigger                                    | Purpose                                                  |
| --------------------------------- | ------------------------------------------ | -------------------------------------------------------- |
| `validate.yml`                    | PR, main push                              | Validate collections and run unit tests                  |
| `quality-lint.yml`                | PR, main push                              | Check formatting and code quality                        |
| `validate-action-pinning.yml`     | PR, manual                                 | Check action SHA pins                                    |
| `semantic-pr-title.yml`           | PR opened, edited, reopened or ready       | Check Conventional Commits titles                        |
| `pr-auto-assign.yml`              | PR opened                                  | Assign a code owner                                      |
| `pr-labeler.yml`                  | PR opened, updated or reopened             | Label changed files                                      |
| `file-breakdown.yml`              | Same-repository PR                         | Update a comment grouping changed files by directory     |
| `dependency-review.yml`           | PR                                         | Check dependency changes for vulnerabilities             |
| `security-audit.yml`              | PR, main push, merge queue, weekly, manual | Scan dependencies with OSV-Scanner                       |
| `codeql.yml`                      | PR, main push, merge queue, weekly, manual | Analyze Python and Actions workflows                     |
| `scorecards.yml`                  | Weekly, manual                             | Run OpenSSF Scorecard                                    |
| `all-checks-gate.yml`             | PR, main push, merge queue                 | Check results for the same commit                        |
| `auto-rerun-on-infra-failure.yml` | Failed validation run                      | Retry failed jobs once for known infrastructure failures |
| `all-checks-gate-rerun.yml`       | Successful retry                           | Refresh a failed gate on the same commit                 |
| `release-pr.yml`                  | Main push, manual                          | Prepare a version bump                                   |
| `release-auto-tag.yml`            | Manifest change on main, manual            | Tag the release                                          |
| `release-publish.yml`             | Version tag push                           | Publish the collections artifact                         |

## All-checks gate and retries

`all-checks-gate.yml` runs on main pushes, PR lifecycle and title changes, and
merge-queue requests. Its dedicated `gate / ✅ All Checks Passed` check waits
for other workflows, check runs and commit statuses on the same head. It fails
closed on drafts, empty check sets, API failures and failed or cancelled checks.
Successful, skipped and neutral conclusions are accepted.

The reusable workflows pin lgtm-ci v0.138.1. Both retry handlers use the
workflow definitions on the default branch and take effect after merge. When
renaming a workflow, update the corresponding `workflow_run` lists. Keep
releases, the gate and both handlers out of those lists.

The caller alone does **not** enforce merge protection. Add its exact context to
a separate required-check ruleset only after merging it and verifying genuine
main-branch execution, preserving every existing protection.

## Security and permissions

The dependency audit uses read-only access. It runs on Mondays at 05:30 UTC as
well as on code changes, so it can catch newly disclosed vulnerabilities. The
file breakdown job needs PR write access to update its summary. It skips fork
PRs. The retry handlers use Actions write access to rerun jobs without checking
out PR code.

## PR Workflow

1. Open PR with Conventional Commit title (e.g., `feat: add new collection`)
2. Auto-assigned to a CODEOWNER
3. Auto-labeled based on changed files
4. Validation runs (JSON, schema, action pinning)
5. Dependency review checks for vulnerabilities
6. Merge to main after approval

## Scripts

Workflow logic lives in `scripts/ci/` to keep YAML clean:

- `validate-json-syntax.sh` - JSON syntax validation
- `validate-manifest-structure.sh` - Manifest schema validation
- `validate-collection-files.sh` - Collection file validation
- `validate-action-pinning.sh` - Action SHA pinning check
- `semantic-pr-title-check.sh` - PR title validation
- `assign-codeowner.sh` - Random CODEOWNER assignment
