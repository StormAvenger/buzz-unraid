# Files in Early Access

Use a separate test instance with disposable media. Anyone who can operate the shared desktop can also manage its files. Keep it on a trusted network or VPN.

## Work through a batch

1. Use Upload or drop files on the desktop. Wait for the transfer to finish. Files opens the Uploads folder after a successful transfer. Select Results for exports.
2. Choose Uploads, Results or read-only Input. Use the breadcrumbs to navigate. Search within the folder and sort by name, type, modification time or size.
3. Check items or click file names. Shift-click selects a range. Ctrl-click or Command-click selects a folder without opening it. Ctrl+A or Command+A selects visible entries. Changing the search, filter or folder clears the selection. Related files selects visible files sharing one base name.
4. Choose Transcribe for selected media. The desktop opens the native settings window for review. Confirm only once. Skip this action when folder watch already imported the recordings. Use Jobs to follow progress.
5. Preview one supported text or audio file, copy text on compatible secure origins or download a selection as a ZIP. Audio decoding depends on the browser. Preview limits are 1 MiB for text and 32 MiB for audio. ZIP bundles are limited to 256 MiB per action. Larger individual downloads stream to disk on browsers with a secure file picker. Other browsers may buffer the file. Use the mapped share for files larger than available browser memory. Uploads are limited to 64 GiB per file.

## Organize and recover

- New folder creates a child of the displayed folder. Rename accepts a complete name for one item. Multiple items use a numbered prefix in displayed order, preserving file extensions. Check the preview and selection before saving.
- Move within the same share, or copy individual files up to 4 GiB each between shares. Choose the destination and select Place here. You can also drag selected items to a child folder to move them. Cross-share moves and recursive copies are unavailable.
- Delete or Move to trash asks for confirmation. Trash lives under .buzz-trash in the original folder. Restore from that same folder. Trash uses storage until you remove items permanently. Hidden folders need to be included in backups. No automatic retention policy is active.
- Delete forever only removes individual trashed files and empty directories. Restore a nonempty directory first to manage its contents. Conflicts are skipped. Check the completion count and refresh before retrying a partial operation.
- The workspace restricts renames, moves and removal while the native job counter is busy. Do not reorganize media while uploads, a settings review, watched imports or external writers are active. Moving a recording may invalidate links in earlier desktop history.
- Up to 200 items per action, 10,000 entries per folder. Hidden names, links and special files are excluded. If a share rejects no-replace rename, Buzz can move ordinary files by creating a hard link, verifying both names refer to the same file and removing the old name. An interruption may leave both names. Check the original folder and Trash before retrying. For folders or shares without hard links, use the host file manager when safe rename is unavailable. Existing destinations are never deliberately replaced.

Existing Linux names containing colons, backslashes or trailing spaces and dots can be listed, downloaded and renamed. Rename them before creating a ZIP. New names must remain portable.

## Deployment checks

The web service runs under the desktop account on a container-local Unix socket. It follows WEB_FILE_MANAGER and restricts the configured allowlist to /input, /uploads and /output. The same nginx server handles the desktop, /buzz-files and /buzz-upload. Preserve the original Host including non-default ports and Origin in reverse proxies. The browser sends same-origin JSON POST requests. Keep any login requirement on this route and never expose the socket.

Verify anonymous access is denied when authentication is configured. Exercise missing mounts, read-only shares, stale selections, duplicate names, failed copies, trash restore after restart and filesystem support on the actual Unraid shares. Keep private recordings, names and logs out of support artifacts.
