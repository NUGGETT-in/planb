-- a brief snapshot now has two possible origins: an uploaded file, or a
-- pasted google sheets link (documentation/08-briefs.md). both go through the
-- same archive-then-parse path in app/brief.py and produce the same shape of
-- snapshot; these columns only record which door it came in by, so the briefs
-- page can say so next to the snapshot hash.

alter table brief add column source     text not null default 'upload';
alter table brief add column source_url text not null default '';
