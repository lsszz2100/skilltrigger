# Security

`skilltrigger` runs the agent command you give it and reads its output. It does not send anything
anywhere else, and it makes no network calls of its own.

- The query is passed as a single argument to the command you configure; it is never sent through a
  shell. If you write your own `--cmd` template around a shell (`sh -c ...`), quoting becomes your
  responsibility.
- Run untrusted skills' trigger checks in a directory and account you are comfortable giving the
  agent access to.
- Please report potential vulnerabilities privately through the repository's GitHub security
  reporting feature, if enabled, or contact the maintainer via GitHub. Do not include live
  credentials or personal information in public issues.

This tool measures activation only. It does not check whether a skill is safe to install.
