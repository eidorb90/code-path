### Code PATH

---
# Code Path's Purpose 
### Code path is meant to be used in place of ai for learning how to improve your existing projects. The target audience of this product is Highschool classrooms where the school doesn't have access to teachers who can teach a programming class. It aims to answer the questions that the teacher cannot while doing so in a way that the user still learns. 

## Code Path's Workflow
1. Upload the repo you want to ask questions on
2. Our system will find the biggest problems in your codebase and generate problems and questions for the user to work on.
3. After answering all of the questions and problems you can submit them to our grader
4. Our grader is a self hosted judge0 instance that runs the users code in an isolated container to see if its output is correct

---

# Known Limitations

#### Only supported language is python

---
# Running CodePath

## Prequsites 
### Your machine needs to have docker installed and running you can find many tutorials for this online here is a link to one https://docs.docker.com/get-docker/ if you're running on a server or headless machine you will need DockerEngine and if you're using something like Mac or Windows use Docker Desktop

### You will need to have access to an ollama model to generate the questions for the users. You can install it here https://ollama.com/download once ollama is installed run this command `ollama pull qwen3-coder:latest`

### You will also need judge0 the options for this is running it on your machine or you will need to use their api. This can be configured in `Judge0Client.py`

## Setup

`uv sync`
`uv lock`

## Start Docker Containers

`docker compose -f docker/docker-compose.yml up --build`

## View Code-Path

`localhost:8000`

## Stop Docker Containers 

`docker compose -f docker/docker-compose.yml down`
