**`devbox run validate` says why it fails (#1705).** In a system or cluster repo it ended without a message when kubeconform failed, because devbox stops a recipe at the first failing command. It now prints what kubeconform found. When a schema could not be downloaded, it tries once more before it turns red. **Action:** run `/platform:update`.
Caused by: unknown
