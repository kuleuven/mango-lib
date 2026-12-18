from irods.access import iRODSAccess
from irods.collection import iRODSCollection
from irods.data_object import iRODSDataObject
from irods.session import iRODSSession

def acls_to_dict(irods_session: iRODSSession, item: iRODSCollection | iRODSDataObject, expand_users: bool = False) -> dict:
    return {acl.user_name: acl.access_name for acl in irods_session.acls.get(item, report_raw_acls=not expand_users)}

def acls_from_dict(acls_dict: dict[str, str], path: str) -> list[iRODSAccess]:
    return [iRODSAccess(access_name, path, user_name) for user_name, access_name in acls_dict.items()]

def inherit_permissions(irods_session: iRODSSession, item: iRODSCollection | iRODSDataObject, parent: iRODSCollection):
    """Replicate the ACLs of `parent` (a collection) onto `item`, recursively and including inheritance if `item` is a collection."""
    source_access = acls_to_dict(irods_session, item)
    destination_access = acls_to_dict(irods_session, parent)
    source_access.update(destination_access) # override accesses for the same user
    for user_name in source_access.keys():
        if user_name not in destination_access:
            source_access[user_name] = "null" # remove accesses missing from source
    for acl in acls_from_dict(source_access, str(item.path)):
        if isinstance(item, iRODSDataObject):
            irods_session.acls.set(acl)
        else:
            irods_session.acls.set(acl, recursive=True)
    if isinstance(item, iRODSCollection):
        inheritance_acl = "inherit" if parent.inheritance else "noinherit"
        irods_session.acls.set(iRODSAccess(inheritance_acl, item.path), recursive=True)

