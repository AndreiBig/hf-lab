# Cum contribui / How to contribute

Orice ajutor e binevenit: erori raportate, idei, traduceri, cod.

1. Fă un **fork** al repo-ului și o ramură nouă (`git checkout -b ideea-mea`).
2. Instalează: `./install.sh`, apoi pornește cu `./start.sh` (http://localhost:7860).
3. Rulează testele înainte de pull request:
   ```bash
   .venv/bin/python -m pip install -r requirements-dev.txt
   .venv/bin/python -m pytest -q tests/
   ```
4. Deschide un **pull request** cu o descriere scurtă: ce schimbă și cum ai verificat.

Reguli simple:
- Interfața e în limba română; păstreaz-o așa (comentariile în cod pot fi și în engleză).
- Nu urca modele, date personale, token-uri sau chei (`.gitignore` le exclude deja).
- O schimbare mare? Deschide întâi un **issue**, ca să o discutăm.

---

Contributions are welcome (bug reports, ideas, translations, code): fork, create a branch, run the tests
(`pytest -q tests/`), and open a pull request. The UI is in Romanian. Never commit models, personal data or tokens.
