# Offer the metadata of a wheel without the wheel

## Problem

An installer that resolves dependencies against this index has to download every candidate wheel completely, only to read the small `METADATA` file inside it.
PEP 658 and PEP 714 describe how an index can offer that file on its own: the link to the wheel announces it, and the file is served at the wheel's address with `.metadata` appended.
The server should do this for the wheels it already has, with no extra files and no manual step.

## Acceptance criteria

- Given a wheel that contains its own `METADATA` file, when a client sends `GET` to the wheel's address with `.metadata` appended (`/packages/<path of the wheel>.metadata`), then the answer is `200` and the body is exactly the content of that file, byte for byte, wherever the wheel lies in the package directories.
- Given such a wheel, when a client opens the project's page under `/simple/`, then the wheel's link carries the two attributes `data-core-metadata` and `data-dist-info-metadata` with the same value: `<algorithm>=<hex digest of the METADATA file>`, with the hash algorithm the server is configured to use for its links, or `true` when the server is configured to use none. The link's text and address, with its fragment, stay as they are today.
- Given a wheel, when its `METADATA` file is looked up, then only the one in the wheel's own `.dist-info` directory at the top level of the archive counts, never that of another project the wheel also contains. The directory belongs to the wheel when its project name is the same as the wheel's under the rules by which this index already compares project names, however either is spelled.
- Given a source archive, an egg, a wheel without its own `METADATA` file, or a wheel that cannot be read (not a zip archive, or damaged), when a client opens the project's page, then the page is still served with every link it has today, and the link of such a file has neither attribute; the file's address with `.metadata` appended is answered with `404`.
- Given a server with access rules for downloads or with a cache lifetime for downloads, when a client asks for a wheel's metadata, then the same access rules and the same caching header apply as for the wheel itself.
- Given a wheel that is uploaded, replaced or removed while the server runs, when a client then opens the project's page or asks for the metadata, then both answers match the wheel that is there now; after a removal the metadata is answered with `404`.
- Given any package directory, when a client uses the start page, the project list under `/simple/`, the file list under `/packages/`, the JSON page of a project or a download, then the answer is the same as today; the metadata is never listed or counted as a package.

## Out of scope

- The JSON form of the `/simple/` pages, and other attributes of the links.
- Metadata of source archives and eggs, and metadata files that lie next to a wheel in the package directory.
- A new command-line option.
