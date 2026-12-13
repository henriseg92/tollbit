# Submissão: ClaudePluginHub (descoberta automática via GitHub)

ClaudePluginHub **descobre repositórios do GitHub automaticamente** — não há formulário de
submissão. O claim é feito com login GitHub.

## Como funciona

1. O ClaudePluginHub varre repositórios públicos do GitHub e usa os metadados do repo
   (nome, descrição, topics) para criar o listing.
2. A **1ª linha do README.md** do repositório é renderizada como o título/listing visível —
   por isso ela deve conter o nome do projeto e o link da homepage.
3. Para reivindicar (claim) o listing: entrar no ClaudePluginHub, **logar com a conta GitHub
   henriseg92** (a mesma dona do repo), localizar o listing de `henriseg92/tollbit` e clicar
   em "Claim" / "Take ownership". Se o listing ainda não aparecer, abrir issue no repo do
   ClaudePluginHub pedindo indexação do repo `henriseg92/tollbit`.

## Primeira linha do README (pronta para colar)

Linha atual do repo (1ª linha do README.md):

```markdown
# ⚡ Tollbit — pay-per-call infrastructure for AI agents
```

**Recomendado** (título de listing com link da homepage — trocar a 1ª linha do README.md por):

```markdown
# ⚡ Tollbit — pay-per-call infrastructure for AI agents ([tollbit.online](https://tollbit.online))
```

> Decisão documentada: a alteração do README.md foi **não feita** neste branch (fora do escopo
> do brief). O humano aplica essa troca manualmente antes/durante o claim, ou mantém a linha
> atual — o listing funciona de qualquer forma, só perde o link na homepage.

## Metadados complementares (para description/topics do repo)

- Descrição do repo GitHub: `Pay-per-call tool marketplace for AI agents — MCP endpoint with credit billing`
- Topics: `mcp`, `ai-agents`, `payments`, `marketplace`, `tools`, `x402`, `credits`, `billing`
- Homepage do repo GitHub: `https://tollbit.online` (Settings → General → Website)

## Checklist rápido

- [ ] Repo público com homepage definida (`https://tollbit.online`)
- [ ] 1ª linha do README com nome + link (texto acima)
- [ ] Description e topics do repo atualizados
- [ ] Login com conta GitHub henriseg92 no ClaudePluginHub
- [ ] Claim do listing (ou pedir indexação por issue se não aparecer)