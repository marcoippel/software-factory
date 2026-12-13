# Software factory (plugin)

Een kleine, uitbreidbare software factory: een **issue** met het label `factory` gaat erin, een **draft pull request** komt eruit. Een mens keurt de spec goed en doet de laatste review en merge.

```
issue → intake → spec (Spec Kit) → [jij keurt de spec goed] → build → checks (script) → review → draft-PR
```

## Installeren in een project

Vereisten (Windows, Linux en macOS; geen bash nodig): Claude Code, Python 3 (`python3`, of `py` op Windows) met `pyyaml`, `git`, en voor het GitHub-platform een ingelogde `gh`.

```
/plugin marketplace add <jouw-org>/factory-marketplace      # of een lokaal pad tijdens ontwikkeling
/plugin install software-factory@factory-marketplace
/software-factory:init                                      # maakt factory/ aan, vult labels, begeleidt checks.py
```

Daarna in het project: `factory/checks.py` invullen (bouwen, testen, formatteren), `CLAUDE.md` laten uitleggen hoe het project draait, en `factory/` committen.

## Gebruiken

1. Maak een issue en geef het label `factory`.
2. Start `/software-factory:run` (of `python3 <plugin>/bin/factory run` in een terminal of CI).
3. De factory plaatst de spec als comment. Akkoord? Geef het issue het label `factory:approved`.
4. De factory bouwt, draait `checks.py`, laat reviewers kijken en opent een **draft-PR**. Jij reviewt en merget.
5. Komt er een vraag (`factory:needs-info`)? Beantwoord die en voeg `factory:answered` toe.

`python3 <plugin>/bin/factory status` toont alle jobs.

## Hoe het in elkaar zit

| Onderdeel | Waar | Rol |
|---|---|---|
| Orkestrator | `bin/factory` | Script. Bezit de toestand, de gates, de pushes. Een agent kan geen stap overslaan. |
| Agents | `agents/*.md` | Prompts voor intake, spec-writer, builder en drie reviewers. Per project te overschrijven in `factory/agents/`. |
| Harness-adapter | `adapters/harness/` | Start één agent met één AI-tool (nu: Claude Code; Codex is een stub). |
| Platform-adapter | `adapters/platform/` | Issues, labels, PR's (nu: GitHub; Azure DevOps is een stub). |
| Profiel | `profiles/<naam>/` | Checks, checklists en beschermde paden per technologie (nu: `dotnet`). |
| Projectconfig | `factory/factory.yaml`, `factory/checks.py` | Alles wat per project of klant verschilt. |

Een klant met een andere tool of ander platform? Zet een eigen adapter in `factory/adapters/<soort>/<naam>.<ext>` en wijzig één regel in `factory.yaml`. Zie `plugins/software-factory/adapters/README.md`.

## Veiligheid

- Issuetekst gaat als **geciteerde data** naar de agents, nooit als instructie.
- Alleen issues met het triggerlabel lopen mee; labels toevoegen kan alleen met triage- of schrijfrechten.
- De orchestrator pusht alleen `factory/*`-branches, merget **nooit** en deployt nooit.
- Wijzigingen in beschermde paden (pipelines, infra, `appsettings*.json`, `factory/**`) laten de gate falen.
- Onleesbare uitkomsten van agents tellen als "niet goedgekeurd" (fail closed).

## Publiceren op GitHub en releasen

De repo zelf is de marketplace: Claude Code haalt de plugin rechtstreeks uit git, er hoeft niets gebouwd te worden. De twee workflows in `.github/workflows/` doen het volgende:

- `ci.yml`: bij elke push en pull request. Controleert de manifests en versies, de YAML-bestanden, shellcheck en de end-to-end-test.
- `release.yml`: bij een tag `vX.Y.Z`. Controleert dat de tag overeenkomt met de versie in `plugin.json` en `marketplace.json`, draait de tests, bouwt `software-factory-X.Y.Z.zip` en `factory-marketplace-X.Y.Z.zip` met `SHA256SUMS`, en maakt er een GitHub Release van.

Een nieuwe versie uitbrengen:

1. Verhoog `version` in `plugins/software-factory/.claude-plugin/plugin.json` én in `.claude-plugin/marketplace.json`.
2. Commit en push naar `main`; wacht tot `ci` groen is.
3. `git tag v0.2.0 && git push origin v0.2.0`.

Zet de repo op **privé** zolang er klantspecifieke dingen in komen. Wie de marketplace wil toevoegen heeft dan leesrechten op de repo nodig.

## Testen

`python3 tests/e2e.py` draait de hele flow met nep-adapters (zonder AI of GitHub): happy path, falende checks, wijziging van een beschermd pad.

## Status

Zie `DESIGN.md` voor wat getest is en wat nog open staat.
