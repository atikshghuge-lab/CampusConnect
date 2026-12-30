-- Keep seat checks and registration inserts in one transaction. Calls for the
-- same event serialize on its event row, including calls served by other workers.
create or replace function public.register_for_event(
    p_user_id uuid,
    p_event_id uuid
)
returns public.registrations
language plpgsql
security definer
set search_path = ''
as $$
declare
    event_row public.events%rowtype;
    registration_row public.registrations%rowtype;
begin
    select * into event_row
    from public.events
    where id = p_event_id
    for update;

    if not found then
        raise exception using errcode = 'P0002', message = 'event_not_found';
    end if;

    if lower(coalesce(event_row.status, 'open')) in ('closed', 'cancelled', 'canceled', 'archived') then
        raise exception using errcode = 'P0001', message = 'event_closed';
    end if;

    if exists (
        select 1 from public.registrations
        where event_id = p_event_id and user_id = p_user_id
    ) then
        raise exception using errcode = 'P0001', message = 'already_registered';
    end if;

    if event_row.capacity is not null and (
        select count(*) from public.registrations where event_id = p_event_id
    ) >= event_row.capacity then
        raise exception using errcode = 'P0001', message = 'event_full';
    end if;

    insert into public.registrations (user_id, event_id)
    values (p_user_id, p_event_id)
    returning * into registration_row;

    return registration_row;
end;
$$;

-- Capacity changes are checked while holding the same event lock used for
-- registration, so editing capacity cannot race a seat reservation.
create or replace function public.update_event_details(
    p_event_id uuid,
    p_title text default null,
    p_capacity integer default null,
    p_status text default null
)
returns public.events
language plpgsql
security definer
set search_path = ''
as $$
declare
    event_row public.events%rowtype;
    registration_count bigint;
begin
    select * into event_row
    from public.events
    where id = p_event_id
    for update;

    if not found then
        raise exception using errcode = 'P0002', message = 'event_not_found';
    end if;

    select count(*) into registration_count
    from public.registrations where event_id = p_event_id;

    if p_capacity is not null and p_capacity < registration_count then
        raise exception using errcode = 'P0001', message = 'capacity_below_registrations';
    end if;

    update public.events
    set title = coalesce(p_title, event_row.title),
        capacity = coalesce(p_capacity, event_row.capacity),
        status = coalesce(p_status, event_row.status)
    where id = p_event_id
    returning * into event_row;

    return event_row;
end;
$$;

-- Event deletion and attendee cleanup are one transaction. The same event-row
-- lock prevents a registration from slipping in while the event is deleted.
create or replace function public.delete_event_with_registrations(p_event_id uuid)
returns boolean
language plpgsql
security definer
set search_path = ''
as $$
declare
    event_row public.events%rowtype;
begin
    select * into event_row
    from public.events
    where id = p_event_id
    for update;

    if not found then
        return false;
    end if;

    delete from public.registrations where event_id = p_event_id;
    delete from public.events where id = p_event_id;
    return true;
end;
$$;

revoke all on function public.register_for_event(uuid, uuid) from public;
revoke all on function public.update_event_details(uuid, text, integer, text) from public;
revoke all on function public.delete_event_with_registrations(uuid) from public;
grant execute on function public.register_for_event(uuid, uuid) to anon, authenticated;
grant execute on function public.update_event_details(uuid, text, integer, text) to anon, authenticated;
grant execute on function public.delete_event_with_registrations(uuid) to anon, authenticated;

-- The UI reads registration rows for counts and attendee details and deletes
-- the selected user's row when they deregister. No-login access is intentional.
grant select, delete on table public.registrations to anon, authenticated;

-- Make the newly granted table visible to PostgREST without waiting for a restart.
notify pgrst, 'reload schema';
