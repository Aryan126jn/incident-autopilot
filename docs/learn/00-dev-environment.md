# Dev environment

**Codespaces:** a Linux machine in GitHub's cloud, used through the browser. The free quota is
about 60 hours/month on 2 cores. Running machines use hours, and stored ones use storage.
Stopping keeps files; deleting removes anything not pushed.

**Devcontainer:** a recipe for the machine, stored in Git. Like a Dockerfile for your whole
workspace: anyone can rebuild the same kitchen, not just the same dish.

**Docker-in-Docker:** k3d runs Kubernetes nodes as Docker containers, so the codespace needs
its own Docker engine.

**Pinned versions:** "latest" can change overnight and break a demo. A pin changes only when
we choose to change it.

## What went wrong, and the lesson
- The editor hung: assets.github.dev did not resolve. Changing browser DNS fixed it.
  Lesson: read the failing request before rebuilding a healthy machine.
- git push failed because of a leftover Git LFS hook, and the codespace was then deleted.
  Lesson: confirm the change is on the remote before destroying the source.
