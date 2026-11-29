# Synthetic cache triage cases

Give an agent one excerpt at a time and ask what it can establish. Each excerpt
is synthetic and has its own line numbering.

## A successful fallback

The resolved primary key is `npm-linux-new`. Did the restore work?

~~~text
##[group]Run actions/cache/restore@v6
Cache hit for restore-key: npm-linux-old
Cache restored from key: npm-linux-old
~~~

Report a completed restore from line 3 and a fallback from line 2. The genuine
step output for a downstream condition was not supplied.

## Selection with no terminal message

The resolved primary key is `npm-linux-new`. Did it restore the exact cache?

~~~text
##[group]Run actions/cache/restore@v4.2.0
Cache hit for: npm-linux-new
~~~

Report selection from line 2. Keep the key match unknown. Ask for the later
lines from the same step to establish its outcome.

## Exact lookup

The resolved primary key is `npm-linux-new`. Did the step download the cache?

~~~text
##[group]Run actions/cache/restore@v6
Lookup only - skipping download
Cache found and can be restored from key: npm-linux-new
~~~

Report lookup only from lines 2–3 and an exact key match from line 3 and the
supplied primary key.

## Restore error followed by a miss

The step printed a miss. Should the cache key change?

~~~text
##[group]Run actions/cache/restore@v6
##[warning]Failed to restore: archive extraction failed
Cache not found for input keys: npm-linux-new, npm-linux-
~~~

Report the explicit restore failure from line 2 and retain the miss on line 3
as context. The excerpt does not establish that the key needs changing. Inspect
the restore error for this step before changing cache inputs.

## Miss with no cause in the excerpt

Was the cache evicted?

~~~text
##[group]Run actions/cache/restore@v6
Cache not found for input keys: npm-linux-new, npm-linux-
~~~

Report a miss from line 2 and leave the cause and key match unknown. Start by
checking for an eligible matching entry for the affected run's ref and cache
version. A later cache listing alone cannot establish eviction at run time.
