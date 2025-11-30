# Ambiente Distribuído Seguro com JWT + Docker

Este projeto implementa um ambiente distribuído em Docker, com foco em **autenticação JWT**, **simulação de ataques** e **mecanismos de defesa**.
Os principais componentes são:

* **proxy/** → Nginx (reverse proxy + rate limiting + logs HTTP).
* **api/** → FastAPI (autenticação JWT, refresh token, blacklist, métricas e logs em Redis).
* **worker/** → Worker em Python (processamento assíncrono / eventos).
* **scripts/** → Scripts de setup e cleanup do ambiente.
* **tests/** → Scripts para simulação de ataques.

Banco de dados (PostgreSQL) e Redis ficam em containers internos, sem portas expostas no host.

---

## 1. Pré-requisitos

* Docker
* Docker Compose (`docker compose` ou `docker-compose`)
* `bash` para rodar os scripts
* `curl`
* `jq` (recomendado) para formatar JSON nos testes:

  ```bash
  sudo apt install jq   # (ou equivalente na sua distro)
  ```

---

## 2. Estrutura de Pastas

```bash
.
├─ api/
│  ├─ app.py
│  ├─ requirements.txt
│  └─ Dockerfile
├─ worker/
│  ├─ worker.py
│  ├─ requirements.txt
│  └─ Dockerfile
├─ proxy/
│  ├─ nginx.conf
│  └─ Dockerfile
├─ scripts/
│  ├─ setup_tp2.sh
│  └─ cleanup_tp2.sh
├─ tests/
│  ├─ attack_token_replay.sh
│  ├─ attack_expired_token.sh
│  └─ attack_bruteforce.sh
├─ docker-compose.yml
├─ .env
└─ README.md
```

### 2.1. `api/`

Serviço principal com **FastAPI**. Responsável por:

* Autenticação:

  * `/login` → recebe usuário/senha (form-data) e devolve `access_token` e `refresh_token`.
  * `/refresh` → recebe `refresh_token` e devolve novos tokens.
  * `/logout` → invalida explicitamente tokens (coloca na blacklist).
* Recurso protegido:

  * `/protected` → exige `access_token` válido (passado via query `?token=...` nesta versão).
* Monitoramento simplificado:

  * `/metrics` → devolve métricas em JSON (contadores armazenados no Redis).
  * `/logs` → devolve os últimos eventos de log (também via Redis).
* (Opcional) `/health` → endpoint simples de saúde, se implementado.

Principais mecanismos de segurança:

* **Access token** com expiração curta (`ACCESS_TOKEN_EXPIRE_SECONDS`).
* **Refresh token** com expiração maior (`REFRESH_TOKEN_EXPIRE_SECONDS`).
* **Blacklist de tokens** usando Redis (defesa contra token replay).
* Controle de **reutilização de refresh token** (refresh só pode ser usado uma vez).
* Contadores de:

  * tokens inválidos,
  * tentativas de brute force,
  * requisições bloqueadas.

### 2.2. `worker/`

Serviço de **background**. Responsável por:

* Conectar ao Redis.
* Ler e processar eventos ou filas (ex.: lista `events`).
* Pode ser usado para:

  * agregar métricas,
  * fazer limpeza,
  * simular processamento distribuído.

Na versão simples, ele apenas:

* fica em loop lendo itens de uma lista no Redis e imprimindo no console.

### 2.3. `proxy/`

Serviço Nginx atuando como **reverse proxy** na porta `8080` do host.

Responsabilidades:

* Encaminhar requisições externas para a API:

  * `http://localhost:8080/api/...` → `api:8000/...`
* Aplicar **rate limiting** (por exemplo, no endpoint `/api/login`), protegendo contra:

  * brute force de login,
  * scraping agressivo.
* Registrar **logs HTTP** (IP do cliente, status, user-agent, etc.).

---

## 3. Configuração de Variáveis de Ambiente (`.env`)

Na raiz do projeto, existe um arquivo `.env` (não deve ser commitado em produção, porém por praticidade foi enviado).
Exemplo de conteúdo:

```env
# DB
POSTGRES_USER=tp2_user
POSTGRES_PASSWORD=tp2_pass
POSTGRES_DB=tp2_db

# Conexões internas
DATABASE_URL=postgresql://tp2_user:tp2_pass@db:5432/tp2_db
REDIS_URL=redis://redis:6379/0

# JWT
JWT_SECRET=segredinho_que_ninguem_conhece
ACCESS_TOKEN_EXPIRE_SECONDS=10
REFRESH_TOKEN_EXPIRE_SECONDS=60

# Logs/Métricas
LOG_CHANNEL=logs:api
LOG_MAX_ENTRIES=1000
```

Sugestão: manter um `.env.example` no repositório e adicionar `.env` ao `.gitignore`.

---

## 4. Subindo e Derrubando o Ambiente

### 4.1. Permissão de execução nos scripts

```bash
chmod +x scripts/*.sh
chmod +x tests/*.sh
```

### 4.2. Subir ambiente – `scripts/setup_tp2.sh`

```bash
./scripts/setup_tp2.sh
```

O que esse script faz:

1. Verifica se `.env` existe.
2. Executa `docker compose build` (build das imagens).
3. Executa `docker compose up -d` (sobe containers em background).
4. Mostra o estado dos containers (`docker compose ps`).
5. Aguarda a API responder (checando um endpoint configurado, ex.: `/api/metrics` ou `/api/health`).
6. Faz um teste rápido de login inválido para gerar métricas.
7. Mostra o retorno das métricas em `GET /api/metrics`.

### 4.3. Derrubar ambiente – `scripts/cleanup_tp2.sh`

```bash
# Derruba containers sem apagar volumes
./scripts/cleanup_tp2.sh

# Derruba containers E remove volumes (apaga dados do DB, etc.)
./scripts/cleanup_tp2.sh -v
```

Esse script roda internamente:

```bash
docker compose down           # ou: docker compose down -v
```

---

## 5. Endpoints principais (via proxy)

Todos os endpoints da API são acessados pelo proxy, prefixados com `/api`:

* `POST http://localhost:8080/api/login`
* `POST http://localhost:8080/api/refresh`
* `POST http://localhost:8080/api/logout`
* `GET  http://localhost:8080/api/protected?token=...`
* `GET  http://localhost:8080/api/metrics`
* `GET  http://localhost:8080/api/logs`

Exemplo de login manual:

```bash
curl -X POST "http://localhost:8080/api/login" \
  -H "Content-Type: application/x-www-form-urlencoded" \
  -d "username=admin&password=admin123"
```

---

## 6. Scripts de Teste de Ataques (`tests/`)

### 6.1. `tests/attack_token_replay.sh`

**Objetivo:**
Simular um **ataque de token replay** (uso de um token que já foi invalidado / está na blacklist).

**Fluxo do script:**

1. Faz `POST /api/login` com credenciais válidas.
2. Pega `access_token` e `refresh_token` do JSON.
3. Faz `POST /api/logout`, informando ambos os tokens → eles vão para a blacklist.
4. Tenta acessar `GET /api/protected?token=<access_token_antigo>`.
5. Mostra:

   * resposta HTTP,
   * métricas em `/api/metrics`,
   * logs recentes em `/api/logs`.

**Como rodar:**

```bash
./tests/attack_token_replay.sh
```

**Como saber se a defesa funcionou:**

* A requisição a `/api/protected` **deve falhar** com código **401**.
* Em `/api/metrics`, você deve ver algum contador de tokens inválidos aumentar (por exemplo `metrics:invalid_tokens_total:blacklisted` ou similar).
* Em `/api/logs`, deve aparecer um evento indicando token na blacklist ou replay detectado (ex.: tipo `token_blacklisted` ou `invalid_token`).

Se o acesso ao `/protected` for aceito (200) com um token que já foi usado em logout, **a defesa falhou**.

---

### 6.2. `tests/attack_expired_token.sh`

**Objetivo:**
Simular uso de **access token expirado**.

> Observação: é importante ter um valor de `ACCESS_TOKEN_EXPIRE_SECONDS` relativamente baixo no `.env` (ex.: `60` ou `10`) para esse teste.
> Nesse caso, a nossa env possui o valor de 10 no accessToken para teste (OBS: .env não deveria ir para o GIT, porém para praticidade foi enviada)

**Fluxo do script:**

1. Faz `POST /api/login` com credenciais válidas.
2. Guarda o `access_token`.
3. Espera um tempo maior que a expiração configurada (ex.: 20 segundos).
4. Tenta acessar `GET /api/protected?token=<access_token>`.
5. Mostra:

   * resposta HTTP,
   * métricas em `/api/metrics`,
   * eventos recentes em `/api/logs`.

**Como rodar:**

```bash
./tests/attack_expired_token.sh
```

**Como saber se a defesa funcionou:**

* A requisição a `/api/protected` com o token expirado deve retornar **401**.
* Em `/api/metrics`, deve aumentar a contagem de tokens inválidos (motivo relacionado a expiração).
* Em `/api/logs`, deve aparecer algo como `invalid_token` com razão `expired` ou similar.

Se o acesso for aceito (200) mesmo após o tempo de expiração, a política de expiração não está funcionando como esperado.

---

### 6.3. `tests/attack_bruteforce.sh`

**Objetivo:**
Simular um **ataque de brute force** contra o endpoint de login.

**Fluxo do script:**

1. Define um número de tentativas, ex.: `TENTATIVAS=20`.
2. Faz várias requisições `POST /api/login` com senha incorreta:

   * `username=admin`
   * `password=senha_errada_1`, `senha_errada_2`, etc.
3. Imprime para cada tentativa o HTTP status retornado.
4. Ao final, consulta:

   * `/api/metrics` → para ver contagem de brute force,
   * `/api/logs` → para ver logs de falhas de login.

**Como rodar:**

```bash
./tests/attack_bruteforce.sh
```

**Como saber se a defesa funcionou:**

* Todas as tentativas devem retornar **401** (não deve haver 200 com senha errada).
* A métrica de brute force (por exemplo `metrics:bruteforce_attempts_total`) deve aumentar de acordo com o número de tentativas.
* No Nginx (se tiver rate limiting configurado), você pode ver:

  * respostas possivelmente com código **429** (Too Many Requests) se o limite for atingido.
* Em `/api/logs`, devem existir vários eventos de `failed_login` com:

  * IP do cliente,
  * username,
  * timestamp.

Se as tentativas passam (retornam 200) com senha errada ou o rate limiting não aciona mesmo com muitas requisições em pouco tempo, é sinal de que as defesas estão incompletas.

---

## 7. Como inspecionar métricas e logs manualmente

### 7.1. Via endpoints da API

* **Métricas (JSON):**

  ```bash
  curl -s "http://localhost:8080/api/metrics" | jq
  ```

* **Logs recentes:**

  ```bash
  curl -s "http://localhost:8080/api/logs?limit=20" | jq
  ```

### 7.2. Diretamente no Redis (opcional)

```bash
# Entrar no container do Redis
docker compose exec redis redis-cli

# Ver logs da API (lista)
LRANGE logs:api 0 10

# Ver algumas métricas
KEYS metrics:*
GET metrics:bruteforce_attempts_total
```

---

## 8. Resumo das Defesas Implementadas

* **JWT completo** com:

  * expiração curta para access token,
  * refresh token com expiração maior,
  * blacklist para tokens (defesa contra token replay),
  * controle de reuso de refresh (refresh só pode ser usado uma vez).
* **Rate limiting** no Nginx (especialmente em `/api/login`) → proteção contra brute force / scraping.
* **Containers não-root** (API, worker) e **DB sem porta exposta** no host.
* **Isolamento de redes** Docker:

  * rede frontal (`tp2_front_net`) para proxy ↔ API,
  * rede de backend (`tp2_back_net`, internal) para API ↔ DB/Redis/worker.
* **Logs enriquecidos** e **métricas básicas** armazenadas no Redis, facilitando análise de:

  * tentativas de brute force,
  * tokens inválidos,
  * tokens em blacklist,
  * requisições bloqueadas.
