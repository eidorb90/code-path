# Code PATH

---

## Code Path's Purpose

Code path is meant to be used in place of ai for learning how to improve your existing projects. The target audience of this product is Highschool classrooms where the school doesn't have access to teachers who can teach a programming class. It aims to answer the questions that the teacher cannot while doing so in a way that the user still learns.

## Code Path's Workflow

```
Clone -> Scan -> Rank findings -> Ollama Explaigns -> Student solves -> Check answers via Judge0
```

1. Upload the repo you want to find problems in.
2. Our system will find the biggest problems in your codebase and generate leetcode style problems and questions for you to work on.
3. After answering a challenge you result will be submitted to our grader and you will get results live.
4. Our grader is a self hosted judge0 instance that runs the users code in an isolated container to see if its output is correct.

## What Code Path finds

1. Bare except
2. errors that get ignored
3. database calls inside of a loop
4. passwords written into the code
5. tests that dont really test anything
6. functions that are too big
7. no tests at all
8. a commited .env file

---

## Tools and Why We Picked Them

| Tool | What it does in CodePath | Why we picked it |
|---|---|---|
| **FastAPI** | Backend routes, auth, and background tasks for scans and grading | Fast and simple Python framework with background tasks built in |
| **Jinja2 + HTMX** | Renders the pages and handles live updates (scan status, grading results, solved markers) | Gives us live pages with almost no JavaScript |
| **MySQL + SQLAlchemy** | Stores users, repos, scans, findings, explanations, problems, and submissions | Reliable relational database. SQLAlchemy lets us work with it in Python |
| **Alembic** | Database migrations | Migrations run automatically on startup, so there is no manual database setup |
| **Ollama (`qwen3-coder`)** | Writes the explanations for each finding and turns findings into practice challenges | Self-hosted, so it's free and student code never gets sent to an outside AI company |
| **Judge0** | Runs student code and the hidden tests in an isolated sandbox | Running untrusted student code directly on our server would be dangerous |
| **Docker Compose** | Packages the app and the MySQL database together | The whole project runs with one command |
| **uv** | Manages Python dependencies | Much faster than pip, and the lock file makes every build the same |
| **highlight.js** | Python syntax highlighting in the editor and code views | Small and works from a single script tag |
| **Python `ast` module** | Powers our own code scanner and checks the AI's challenges | Lets us read code the way Python does without running it |

---

## Running CodePath

### Prequsites

> [!WARNING]
> This project depends on OLLAMA and JUDGE0 without setting up your own hosted versions of them or using their API CODE-PATH WILL NOT WORK

1. Your machine needs to have docker installed and running you can find many tutorials for this online here is a link to one <https://docs.docker.com/get-docker/> if you're running on a server or headless machine you will need DockerEngine and if you're using something like Mac or Windows use Docker Desktop
2. You will need to have access to an ollama model to generate the questions for the users. You can install it here <https://ollama.com/download> once ollama is installed run this command:
   ```bash
   ollama pull qwen3-coder:latest
   ```
3. You will also need judge0 the options for this is running it on your machine or you will need to use their api. This can be configured using the `JUDGE0_URL` docker env var. If left blank then it will default sending the api calls to the Judge0 api which you need a key for, you can get a key here <https://rapidapi.com/judge0-official/api/judge0-ce/pricing>

### Configure

CodePath needs to know where your Ollama and Judge0 servers are. Set them with environment variables. The easiest way is to make a `.env` file inside the `docker/` folder:

```env
OLLAMA_HOST=http://host.docker.internal:11434
OLLAMA_MODEL=qwen3-coder:latest
JUDGE0_URL=http://host.docker.internal:2358
JUDGE0_RAPID_API_KEY=
```

### Setup

```bash
uv sync
uv lock
```

### Start Docker Containers

```bash
docker compose -f docker/docker-compose.yml up --build
```

### View Code-Path

<http://localhost:8000>

### Stop Docker Containers

```bash
docker compose -f docker/docker-compose.yml down
```

---

## Challenges and How We Solved Them

### 1. Judge0 wouldn't run any code

**Problem:** Every submission came back as an error, and Judge0's error message was base64 encoded, so we couldn't even read it.

**Why:** Our server uses cgroup v2, which Judge0 1.13.1 doesn't fully support with its default settings.

**Fix:** We decoded Judge0's error messages so we could see what was failing. Then we turned on the per-process time and memory limits, which work with cgroup v2.

### 2. The AI wrote broken challenges

**Problem:** Most challenges the AI generated couldn't be used. It would:

- copy class methods that can't run on their own
- use type hints that Python 3.8 (what Judge0 runs) doesn't support
- import outside libraries that Judge0 doesn't have
- fix the bug in the starter code, so there was nothing left for the student to solve
- write tests that faked things instead of actually testing the code

**Fix:**

- We rewrote the prompt with clear rules and a worked example.
- We added an automatic check on every challenge before a student sees it:
  - the code has to parse as Python 3.8
  - it can only import the standard library
  - the bug has to still be in the starter code
  - the reference solution has to pass every test in Judge0
- If a check fails, the error goes back to the AI so it can fix its own mistake, with up to 5 tries.

---

## Known Limitations

1. Only supported language is python.
2. Due to no github OAuth setup we can only scan public github repos.
3. Challenges aren't made for every finding but only the ones that are tied to a single function.
