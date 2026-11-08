CREATE TABLE IF NOT EXISTS licences (
  id TEXT PRIMARY KEY,
  key_hash TEXT NOT NULL UNIQUE CHECK(length(key_hash)=64),
  label TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('active','revoked')),
  expires_at INTEGER,
  created_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS licence_events (
  event_id INTEGER PRIMARY KEY AUTOINCREMENT,
  licence_id TEXT NOT NULL REFERENCES licences(id),
  action TEXT NOT NULL,
  occurred_at INTEGER NOT NULL
);

-- Additive archive support; does not alter existing licence status or expiry.
CREATE TABLE IF NOT EXISTS deleted_licences (
 id TEXT PRIMARY KEY,
 label TEXT NOT NULL,
 expires_at INTEGER,
 created_at INTEGER NOT NULL,
 updated_at INTEGER NOT NULL,
 deleted_at INTEGER NOT NULL,
 events_json TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS archive_revoked_licence
BEFORE DELETE ON licences
BEGIN
 SELECT CASE WHEN OLD.status <> 'revoked' THEN RAISE(ABORT, 'Revoke the licence before deleting it') END;
 INSERT INTO deleted_licences(id,label,expires_at,created_at,updated_at,deleted_at,events_json)
 VALUES(OLD.id,OLD.label,OLD.expires_at,OLD.created_at,OLD.updated_at,CAST(strftime('%s','now') AS INTEGER),
   (SELECT json_group_array(json_object('action',action,'occurred_at',occurred_at)) FROM
     (SELECT action,occurred_at FROM licence_events WHERE licence_id=OLD.id ORDER BY event_id)));
 DELETE FROM licence_events WHERE licence_id=OLD.id;
END;
