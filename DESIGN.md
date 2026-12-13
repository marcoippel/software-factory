# Ontwerp en open punten

## Uitgangspunten

1. **Harde regels in een script, oordelen bij agents.** De toestandsmachine in `bin/factory` kent alleen legale overgangen. Agents schrijven een resultaatbestand; het script beslist wat er daarna gebeurt.
2. **Alles wat verschilt per klant zit achter een adapter of in config.** AI-tool, platform en technologie zijn los van elkaar te wisselen.
3. **Faal gesloten.** Onleesbare intake-uitkomst telt als hoog risico, een onleesbaar review-oordeel als "wijzigingen nodig", een crash parkeert de job als `failed`.
4. **Mens op de belangrijke punten.** Spec-goedkeuring vooraf (standaard altijd), review en merge achteraf. Er is geen auto-merge.

## Toestanden

```
new → intake → spec → spec_review → build → gate → review → ready
        │ ↘ needs_info (wacht op auteur)     ↑      │       │
        └→ rejected                          └──────┴───────┘  (max `rounds` keer terug naar build)
                                 na de laatste ronde → needs_human
```

`failed` is vanuit elke levende toestand bereikbaar. `ready`, `needs_human`, `rejected` en `failed` zijn eindtoestanden.

## Wat is getest

- `tests/e2e.py`: volledige flow met nep-adapters. Drie scenario's slagen: happy path tot draft-PR, falende checks, wijziging van een beschermd pad. Controleert ook dat er alleen `factory/*`-branches worden gepusht en dat PR's draft zijn.

## Wat nog niet is geverifieerd

- **De Claude Code-adapter** (`adapters/harness/claude-code.py`): de gebruikte opties (`-p`, `--permission-mode acceptEdits`, `--allowedTools`, prompt via stdin) zijn niet tegen de geïnstalleerde versie uitgeprobeerd.
- **Spec Kit headless:** de spec-writer-prompt beschrijft de Spec Kit-stappen, maar of die commando's in een niet-interactieve sessie bruikbaar zijn, is nog niet uitgezocht. De terugval is zelf spec/plan/tasks schrijven.
- **De GitHub-adapter** is niet tegen een echte repo gedraaid.
- **`${CLAUDE_PLUGIN_ROOT}` in skills** en de installatie via `/plugin marketplace add` zijn niet in een echte Claude Code-sessie geprobeerd. De structuur volgt de actuele plugin-documentatie.
- **`factory init`** is niet end-to-end getest met een echt platform.

## Bewust nog niet gebouwd

- Meerdere jobs tegelijk (nu sequentieel, `concurrency: 1`).
- Dashboard, scorers en benchmarks.
- Adapters voor Codex en Azure DevOps (stubs met de interface).
- Opnieuw laten bewerken van een spec op basis van commentaar (nu: label verwijderen en opnieuw starten).
- Een tweede profiel naast `dotnet`.

## Relatie met andere factories

- **ZazenCodes v2** (GPLv3): inspiratie voor de issue-gedreven loop, intake, de gate als script en escalatie. Er is **geen code overgenomen**.
- **Open Factory Spec** (MIT): inspiratie voor `factory.yaml`, stages met gates, scheiding van flow en runtime, en het idee van scorers en benchmarks. `factory.yaml` is hier **geïnspireerd op** die spec maar niet ertegen gevalideerd; een mapping of export naar het officiële formaat is een vervolgstap.
- **Spec Kit** zit in de spec-stap.

## Licentie

Nog te kiezen. Er is bewust geen LICENSE-bestand toegevoegd.
