# Submissão: registro oficial MCP (registry.modelcontextprotocol.io)

Materiais prontos para colar. O registro oficial exige **autenticação do namespace** antes do
publish — há dois caminhos (A: GitHub, sem DNS; B: DNS no domínio tollbit.online, mais "oficial").
**Não submeta nada antes de o humano criar a conta GitHub / ter acesso ao DNS de tollbit.online.**

---

## 1. server.json (arquivo completo — pronto para colar)

Salve como `server.json` na raiz de um diretório próprio (ex.: `C:\tollbit-registry\`).

Opção A — namespace GitHub (recomendado para começar, sem DNS):

```json
{
  "$schema": "https://static.modelcontextprotocol.io/schemas/2025-12-11/server.schema.json",
  "name": "io.github.henriseg92/tollbit",
  "title": "Tollbit",
  "description": "Pay-per-call tool marketplace for AI agents: MCP endpoint, credit billing, sell your own tools.",
  "version": "1.0.0",
  "websiteUrl": "https://tollbit.online",
  "repository": {
    "url": "https://github.com/henriseg92/tollbit",
    "source": "github"
  },
  "remotes": [
    {
      "type": "streamable-http",
      "url": "https://tollbit.online/mcp",
      "headers": [
        {
          "name": "Authorization",
          "description": "Your Tollbit API key (Bearer token, starts with tb_live_). Create one at https://tollbit.online/signup",
          "isRequired": true,
          "isSecret": true
        }
      ]
    }
  ]
}
```

Opção B — namespace do domínio (troque `name` para `"online.tollbit/tollbit"` e use o passo DNS
da seção 2 em vez do GitHub). Reverse-DNS de `tollbit.online` = `online.tollbit`.

Notas de validação (já conferidas contra o schema 2025-12-11):
- `description` tem limite de **100 caracteres** no registro (o texto acima tem 95).
- `version` deve ser semver (`1.0.0`).
- O servidor é **remoto** (streamable-http), portanto usa `remotes`, não `packages`.
- A API exige `Authorization: Bearer <api_key>`; declarado como header obrigatório e secreto.

---

## 2. Instalar o mcp-publisher (CLI oficial)

Windows (PowerShell):

```powershell
$arch = if ([System.Runtime.InteropServices.RuntimeInformation]::ProcessArchitecture -eq "Arm64") { "arm64" } else { "amd64" }; Invoke-WebRequest -Uri "https://github.com/modelcontextprotocol/registry/releases/latest/download/mcp-publisher_windows_$arch.tar.gz" -OutFile "mcp-publisher.tar.gz"; tar xf mcp-publisher.tar.gz mcp-publisher.exe; Remove-Item mcp-publisher.tar.gz
```

Outros sistemas: `brew install mcp-publisher` ou binários em
https://github.com/modelcontextprotocol/registry/releases (Linux/macOS, amd64/arm64).

---

## 3. Autenticar o namespace

### Opção A — GitHub (mais simples; não precisa de DNS)

```bash
mcp-publisher login github
```

Abre o navegador para device-flow; faça login com a conta **henriseg92**. O publisher gera uma
chave e registra a posse do namespace `io.github.henriseg92`.

### Opção B — DNS TXT no domínio tollbit.online (verificação de domínio)

Gere o par de chaves (requer OpenSSL 3+):

```bash
openssl genpkey -algorithm Ed25519 -out key.pem
PUBLIC_KEY="$(openssl pkey -in key.pem -pubout -outform DER | tail -c 32 | base64)"
echo "tollbit.online. IN TXT \"v=MCPv1; k=ed25519; p=${PUBLIC_KEY}\""
```

O último comando imprime a linha de prova. **Valor exato a configurar no DNS** (painel do
provedor de tollbit.online):

| Campo | Valor |
|---|---|
| Tipo | `TXT` |
| Host/Nome | `@` (raiz do domínio `tollbit.online` — sem seletor `_mcp-registry`) |
| Valor | `v=MCPv1; k=ed25519; p=<BASE64_DA_CHAVE_PUBLICA_32_BYTES>` (o valor impresso pelo comando acima) |
| TTL | padrão (600 ou 3600) |

Aguarde a propagação (verifique com `nslookup -type=TXT tollbit.online` ou
https://dnschecker.org), depois:

```bash
MCP_PRIVATE_KEY="***" mcp-publisher login dns --domain "tollbit.online"
```

O publisher confirma a posse do namespace `online.tollbit`.

---

## 4. Validar e publicar

```bash
mcp-publisher validate ./server.json
mcp-publisher publish
```

Depois do publish, confirme a listagem:

```bash
curl "https://registry.modelcontextprotocol.io/v0.1/servers?search=tollbit"
```

---

## 5. O que NÃO fazer

- Não faça `mcp-publisher logout github` depois de publicar (revoga a posse do namespace).
- Não coloque a API key real em `server.json` — o header é declarado como `isSecret` e o valor
  fica no cofre do cliente MCP, não no registro.
- Se trocar o e-mail de contato/website depois, republique com novo `version`.