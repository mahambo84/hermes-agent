---
name: local-model-workflow
description: Workflow for using local OpenAI-compatible models at 192.168.2.107:1234
category: devops
steps:
  - Check configuration: cat /tmp/model_config.json
  - Use local endpoint: http://192.168.2.107:1234/v1
  - Switch modes by updating config.json

notes:
  - Local model endpoint: http://192.168.2.107:1234/v1
  - Config path: /tmp/model_config.json
  - OpenAI-compatible API format
---
# No additional content needed