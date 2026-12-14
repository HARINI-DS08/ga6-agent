# GA6 chart agent: setup (Mac)

Do this only after your other GA6 answers are filled in and saved.

1. GitHub: create a **public** repo `ga6-agent` under HARINI-DS08. Upload these files
   (keep the path `.github/workflows/agent.yml`; `git push` is safer than drag and drop for hidden folders).
2. In the repo: Settings > Pages > Deploy from a branch > `main` / root.
3. On your Mac, in this folder:
       pip3 install playwright
       python3 login.py
   Then `pbcopy < state.json`.
4. Repo Settings > Secrets and variables > Actions > New repository secret:
   - `EXAM_STATE`   paste the copied text
   - `EXAM_EMAIL`   the email you use for GA6
   - `AIPIPE_TOKEN` from https://aipipe.org/login
5. Actions tab > ga6-agent > Run workflow, **tick "test"**. It must end with TEST PASSED.
6. Run workflow again **without** the tick. Now you can sleep.
7. Next morning: open GA6 yourself and check the score and "Saved:" time.

If you change any GA6 answer later, repeat steps 3 and 4 (EXAM_STATE).
After it is done, disable the workflow and delete `state.json`.
