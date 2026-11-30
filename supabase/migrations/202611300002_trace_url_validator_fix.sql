-- Use an explicit dot character class so SQL string escaping cannot change URL validation.
create or replace function public.is_safe_public_https_url(p_url text)
returns boolean
language plpgsql
immutable
set search_path = ''
as $$
declare
  v_rest text;
  v_authority text;
  v_host text;
  v_port text;
begin
  if p_url is null or char_length(p_url) > 2048 or p_url !~* '^https://' or p_url ~ '[[:space:]]' then
    return false;
  end if;
  v_rest := substr(p_url, 9);
  v_authority := split_part(split_part(split_part(v_rest, '/', 1), '?', 1), '#', 1);
  if position('@' in v_authority) > 0 then return false; end if;
  if v_authority ~ ':[0-9]+$' then
    v_port := split_part(v_authority, ':', 2);
    if v_port <> '443' then return false; end if;
    v_authority := left(v_authority, char_length(v_authority) - char_length(v_port) - 1);
  elsif position(':' in v_authority) > 0 then
    return false;
  end if;
  v_host := lower(trim(trailing '.' from v_authority));
  if v_host = '' or position('.' in v_host) = 0 then return false; end if;
  if v_host ~ '^([0-9]{1,3}[.]){3}[0-9]{1,3}$' or v_host ~ '^[0-9.]+$' then return false; end if;
  if v_host !~ '^[a-z0-9.-]+$' or v_host like '%..%' then return false; end if;
  if v_host = 'localhost' or v_host = 'localhost.localdomain' or v_host = 'metadata.google.internal'
     or v_host like '%.localhost' or v_host like '%.local' or v_host like '%.internal'
     or v_host like '%.lan' or v_host like '%.home.arpa' then return false; end if;
  return true;
end;
$$;
