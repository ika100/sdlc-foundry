**Template-render tests no longer fail when several test runs share a machine (#1669).** Shared renders (copier through `uv tool run`) now take a machine-wide file lock, retry once, and a failed render shows the child's stderr tail instead of a bare `CalledProcessError`.
Caused by: unknown
