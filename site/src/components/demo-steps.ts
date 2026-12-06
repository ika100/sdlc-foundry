// The steps of the recorded local run (2026-11-29, sdlc-foundry 5.30.0 at commit 3d798a85, system owner demo-org, folder
// ~/work) for DemoWalkthrough.astro. `at` is the chapter marker's time in site/public/demo/demo-run.cast.gz (waits cut to
// at most 1.5 s); `time` is the step's real wall-clock time in the raw recording. Every command and result below is in
// the recording; nothing reached GitHub. `say` is the sentence you would type in Claude Code for the step (Claude then
// picks the plugin command); the recording typed the shell commands in `command` instead, so `say` is empty where only
// CI or Argo CD does the step in the GitHub flow.

export interface Section { heading: string; text?: string; items?: string[]; code?: string }
export interface Step {
  title: string; short: string;
  /** what you would say in Claude Code; empty when CI or Argo CD does the step in the GitHub flow */
  say: string;
  /** the command that runs (the plugin command Claude picks for `say`, or the shell command) */
  run: string;
  /** what was typed in the recording */
  command: string; at: number;
  /** real wall-clock time of the step in the recording */
  time: string;
  sections: Section[]; links: { label: string; href: string }[];
}

export const steps: Step[] = [
  {
    title: 'Create the system', short: 'System',
    say: 'Create a system named taskboard with a Python API and a Next.js web UI from taskboard.yaml',
    run: '/system:new taskboard.yaml (recorded: cplat system new taskboard.yaml --no-github --org demo-org)',
    command: 'cat taskboard.yaml · cplat system new taskboard.yaml --no-github --org demo-org', at: 0.011, time: '24 s',
    sections: [
      { heading: 'What runs', items: [
        '<code>taskboard.yaml</code> names the system, its owner <code>demo-org</code> and two components: a Python API and a Next.js web UI.',
        '<code>cplat system new</code> renders three local repos from their templates: <code>taskboard-gitops</code>, <code>taskboard-api</code> and <code>taskboard-web</code>, each with a first commit on <code>main</code>.',
      ] },
      { heading: 'Result', text: 'Three repos in <code>~/work</code>. With <code>--no-github</code> nothing is pushed: the command prints the GitHub steps instead of running them.' },
    ],
    links: [],
  },
  {
    title: 'Describe the system', short: 'Describe',
    say: 'Turn on observability in dev and add the API and the web UI to the system',
    run: '/system:set --env dev --observability lgtm · /component:add (recorded: cplat system set … · devbox run render)',
    command: 'cplat system set --env dev --observability lgtm · cat ../components.yaml >> applications/taskboard/system.yaml · devbox run render', at: 5.525, time: '13 s',
    sections: [
      { heading: 'What runs', items: [
        '<code>cplat system set</code> turns on the Grafana stack for dev in <code>system.yaml</code>.',
        'The two component entries are added to <code>system.yaml</code> by hand. <code>/component:add</code> writes the same entries, but it reads the repos from GitHub, so it cannot run here.',
        '<code>devbox run render</code> writes the Kubernetes manifests of both components and the dev collector from <code>system.yaml</code>.',
      ] },
      { heading: 'Result', text: '23 rendered files: a deployment, service and route per component in dev, and the OpenTelemetry collector.' },
    ],
    links: [],
  },
  {
    title: 'Start the cluster', short: 'Cluster', say: 'Start a local cluster',
    run: 'devbox run cluster-up (recorded: WITH_ARGO=0 devbox run cluster-up)', command: 'WITH_ARGO=0 devbox run cluster-up', at: 18.281, time: '3 min',
    sections: [
      { heading: 'What runs', text: 'A k3d cluster with the Gateway API, External Secrets and the Grafana stack (Grafana, Prometheus, Tempo, Loki). <code>WITH_ARGO=0</code> leaves out Argo CD: it reads the gitops repo from GitHub.' },
      { heading: 'Result', text: '<code>Cluster k3d-taskboard-local is ready (Gateway API only, no ArgoCD).</code>' },
    ],
    links: [],
  },
  {
    title: 'Build and pin the images', short: 'Images', say: '',
    run: 'docker build · k3d image import · devbox run pin dev <component> <tag>',
    command: 'docker build -q -t ghcr.io/demo-org/taskboard-api:$tag ../taskboard-api · devbox run k3d image import … · devbox run pin dev taskboard-api $tag', at: 32.032, time: '34 s',
    sections: [
      { heading: 'In the GitHub flow', text: 'CI does this step: it builds each image on a merge to <code>main</code> and publishes it to GHCR, and a pin PR sets the tag in dev. You say nothing.' },
      { heading: 'What runs', items: [
        'Each component image is built from its repo and tagged <code>sha-</code> plus the commit, as CI tags it.',
        '<code>k3d image import</code> loads it into the cluster, so no registry is needed.',
        '<code>devbox run pin</code> pins the tag in dev, the step the pin-dev workflow runs after a merge to <code>main</code>.',
      ] },
      { heading: 'Result', text: '<code>taskboard-api in dev: latest -> sha-499aa87…</code> and the same for <code>taskboard-web</code>.' },
    ],
    links: [],
  },
  {
    title: 'Apply to dev', short: 'Apply', say: '',
    run: 'kubectl apply -k applications/taskboard/…/dev/…',
    command: 'kubectl --context k3d-taskboard-local -n taskboard-dev apply -k applications/taskboard/overlays/dev/taskboard-api', at: 64.067, time: '15 s',
    sections: [
      { heading: 'In the GitHub flow', text: 'Argo CD does this step: it syncs the gitops repo\'s <code>main</code> to dev after the pin PR merges. You say nothing.' },
      { heading: 'What runs', text: 'The rendered dev manifests are applied with <code>kubectl apply -k</code>: the collector first, then both components. Argo CD would sync the same files from <code>main</code>.' },
      { heading: 'Result', text: '<code>deployment "taskboard-api" successfully rolled out</code>, and the same for <code>taskboard-web</code>.' },
    ],
    links: [],
  },
  {
    title: 'Check it', short: 'Check', say: 'Show me the status of taskboard',
    run: '/system:status (recorded: curl …/health · cplat system status)', command: 'curl -s --retry 10 http://taskboard-api.taskboard-dev.localhost:8088/health · cplat system status --context k3d-taskboard-local', at: 79.523, time: '21 s',
    sections: [
      { heading: 'What runs', text: 'Both health endpoints through the Gateway, then <code>cplat system status</code>.' },
      { heading: 'Result', items: [
        'Both answer <code>{"status":"ok"}</code>.',
        'The status table shows the pinned tags in dev. CI and Argo CD read <code>?</code> and <code>unknown</code>, because there is no GitHub repo and no Argo CD in this run.',
      ] },
    ],
    links: [],
  },
];

/** Parts of the recording (the index of their first step and a heading); this run is one part. */
export const parts: { from: number; title: string; text: string }[] = [];

/** The run at a glance (from the recording). */
export const glance: { value: string; label: string }[] = [
  { value: '≈ 5 min', label: 'from a manifest to two components answering in dev, waits included' },
  { value: '6', label: 'steps, every one typed in the shell; 4 have a sentence you would say in Claude Code, 2 are done by CI and Argo CD' },
  { value: '2', label: 'components: a Python API and a Next.js web UI' },
  { value: '0', label: 'GitHub steps: the repos, images and cluster stay on the machine' },
];
