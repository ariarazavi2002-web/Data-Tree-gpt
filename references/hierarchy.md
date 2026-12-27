# Project hierarchy (schema 3)

Each entity has stable kind:id identity and a validated entity.json. Projects are top-level parents; activities (chat, work, codex) belong to exactly one project or are standalone (project_id null or omitted). Each activity has its own memory and sessions under its parent path. Project records live directly in projects/<id>/memory and are the shared project context. Global user, agent, shared and environment entities live in entities/<kind>/<id>. The registry is derived from entity files by tree; no duplicate canonical index is maintained.

Path rules:
- projects/<project>/entity.json
- projects/<project>/{chats,work,codex}/<activity>/entity.json
- standalone/{chats,work,codex}/<activity>/entity.json
- <entity-base>/memory/<record-type>/<record-id>.md
- entities/agent/<agent>/skills/<skill>/<optional-topic-folders>/<leaf>.md for knowledge records whose ID is `skill--<skill>--<topic>--<leaf>`. Each segment is a lowercase stable ID; depth is variable. At least a skill and leaf are required. No empty folders or duplicate canonical leaf copies. The full record ID and scope still govern recall, sync, backup and recovery.
- <activity-base>/sessions/<session-id>.json
- projects/<project>/handoffs/<handoff-id>.json

Parent must exist before child creation. IDs unique within kind across the workspace. No peer activity links; use explicit handoffs. Project links on an activity must match its parent. Global/parent links may reference global entities, not other projects or activities. Only explicitly authorized scopes are loaded. Parent inheritance and linked global memory are candidate scopes, not permissions. No sibling inheritance. Shared project decisions are recorded once with evidence, not copied to each activity. A move or reparent requires an explicit reviewed migration; no automatic migration or duplicate entity paths. Folder paths do not enforce GitHub access controls.

Full project recovery requires explicit authorization for every member. Individual recovery includes only the selected activity plus approved parent and directly linked global scopes. These are Markdown context exports, not native restoration of platform projects, chats or attachments. Full snapshot restoration is separate.
