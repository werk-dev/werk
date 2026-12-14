# Software kit: extra steps for /werk:new

In a code repository this kit is the default: the workspace goes in `werk/` and is committed with the code.

Short-lived files (pull request body, protection request) go in `werk/_review/`, never in a system temp folder; create it first with `mkdir -p "werk/_review"` and delete each after use.

1. Git first. This kit needs a git repository. Run `git -C "<absolute path>" rev-parse --is-inside-work-tree`. When it does not print `true`, say in one line that the software kit needs a git repository, and offer two ways: `git init` now, only after a yes (run it as `git -C "<absolute path>" init`), or go on with the blank kit. A manifest without git is not enough. When it prints `true`, run `git -C "<absolute path>" rev-parse --show-toplevel` and use the folder it prints as the absolute path from then on, for `ws` and for git: the workspace sits at the top of the repository.
2. Checks. Turn the answer to the first question into `checks` in the plan: one `{"name": "...", "command": "..."}` per command, as the person typed it. Run each command once in the repository root and show the result as pass or fail. A failing command stays in the list; say what it printed.
3. Stages. Show the five stages, 01_spec, 02_plan, 03_build, 04_verify and 05_ship, with their jobs. They are fixed: do not offer to drop one. Offer the lane instead: a small change skips the stages ([lanes](shared/lanes.md) in the kit, `_shared/lanes.md` once built).
4. After `ws new` builds the workspace, commit it. A fresh clone needs every file of the setup, so stage the setup by name: `git -C "<absolute path>" add -- werk .gitignore` and each instruction file the build changed (`CLAUDE.md`, `AGENTS.md`); never `git add -A`, never `git commit -a`. First run `git -C "<absolute path>" rev-parse --verify HEAD`. When it fails, the repository has no commit yet and there is nothing to branch from: the skill makes no workspace branch (its step 11) and this kit opens no pull request. Ask the person; on a yes, stage the setup by name, then `git commit`: they are the first commit on the current branch. Say that every later change uses a branch and a pull request. When it succeeds and the current branch is the default branch (the person said to stay), run `git -C "<absolute path>" switch -c werk-workspace` and say so in one line: this kit never commits on the default branch. Otherwise commit on the branch the skill is on after its step 11, never on a second branch. Then stage the setup by name and `git commit`. Then find the GitHub remote: `origin` if its URL points to github.com, else the first remote in `git remote -v` whose URL does. Name `<owner>/<repo>` once, from that remote's URL, and use it for the push, the pull request and the protection. With several GitHub remotes, say which one it uses in one line before the push. With a remote and gh working (`gh auth status` exits 0), push with `git push -u "<remote>" HEAD` and open the pull request with `gh pr create --repo "github.com/<owner>/<repo>" --base "<default branch>"`. Without a remote, or when gh is missing or not signed in, say in one line what is left to do by hand: push the branch and open the pull request.
5. Branch protection. Only on a yes to the second question, only once, only when step 4 found a GitHub remote and gh works, and not when step 4 made the first commit: nothing is pushed yet, so say it can be set up later. Use the <owner>/<repo> that step 4 named. Without a GitHub remote, say what is left to do by hand. First read what exists:

   `gh api --hostname github.com "repos/<owner>/<repo>/branches/<default branch>/protection"`

   - It answers with a protection (exit 0): change nothing. Say in one line that the branch already has protection rules, nothing was changed, and "Require a pull request before merging" can be turned on in the repository settings under Branches if it is not on yet.
   - It answers "Branch not protected" (404): write this to `werk/_review/protect.json`,

     ```json
     {"required_status_checks": null, "enforce_admins": true, "required_pull_request_reviews": {"required_approving_review_count": 0}, "restrictions": null}
     ```

     then run `gh api --hostname github.com -X PUT "repos/<owner>/<repo>/branches/<default branch>/protection" --input "werk/_review/protect.json"`. On success, say in one line that the owner can turn it off in the repository settings. On a refusal (a private repository on a free plan cannot protect branches), say why in one line and go on.
   - Any other failure: say why in one line and go on.
