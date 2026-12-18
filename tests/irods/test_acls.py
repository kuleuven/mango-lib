import dotenv
import os
import pytest
import uuid
from irods.access import iRODSAccess
from irods.collection import iRODSCollection
from irods.session import iRODSSession
from pytest_cases import fixture


dotenv.load_dotenv()

TEST_ZONE = os.getenv("TEST_ZONE", "") # define for corroboration
TEST_PROJECT = os.getenv("TEST_PROJECT", "") # defaults to user
TEST_ACL_USER1 = os.getenv("TEST_ACL_USER1", "alice")
TEST_ACL_USER2 = os.getenv("TEST_ACL_USER2", "bob")


from mango_lib.irods import acls

def test_acls_from_dict():
    acls_dict = {"user1": "read", "user2": "write", "user3": "own", "user4": "null"}
    path = "/path/to/item"
    acls_list = acls.acls_from_dict(acls_dict, path)
    assert len(acls_list) == len(acls_dict)
    assert all(isinstance(acl, acls.iRODSAccess) for acl in acls_list)
    for acl in acls_list:
        assert acl.path == path
        assert acl.user_name in acls_dict
        assert acl.access_name == acls_dict[acl.user_name]

# @todo use monkeypatching like test_query.py
@fixture(scope="module")
def irods_session():
    
    from mango_lib.irods.auth import get_zone_operator_session
    session = get_zone_operator_session(TEST_ZONE, client_user = os.getenv("TEST_ACL_USER1", "operator"))
    yield session
    session.cleanup()

@fixture(scope="module")
def collection(irods_session):
    project_dir = TEST_PROJECT or irods_session.username
    path = f"/{irods_session.zone}/home/{project_dir}/mangoflow_acl_tests"
    if not irods_session.collections.exists(path):
        irods_session.collections.create(path)
        irods_session.acls.set(iRODSAccess("write", path, project_dir))
    return path

@fixture(scope="module")
def acls_dictA(irods_session):
    return {TEST_PROJECT: "read", "public": "write", irods_session.username: "own"}

@fixture(scope="module")
def acls_dictB(irods_session):
    acls_dict = {TEST_PROJECT: "read", "public": "write", TEST_ACL_USER1: "own"}
    acls_dict[irods_session.username] = "own"
    return acls_dict

@fixture(scope="module")
def acls_dictC(irods_session):
    acls_dict = {TEST_PROJECT: "own", "public": "null", TEST_ACL_USER2: "write"}
    acls_dict[irods_session.username] = "own"
    return acls_dict

@fixture(scope="module")
def data_object_with_acls(irods_session, collection, acls_dictA):
    data_object_path = f"{collection}/acls_test_data_object_{uuid.uuid4()}.txt"
    data_object = irods_session.data_objects.create(data_object_path)
    acls_list = acls.acls_from_dict(acls_dictA, data_object_path)
    for acl_item in acls_list:
        irods_session.acls.set(acl_item)
    yield data_object
    irods_session.data_objects.unlink(data_object_path, force=True)

@fixture(scope="module")
def collections_with_acls_A(irods_session, collection, acls_dictB):
    collection_path = f"{collection}/acls_test_collection_A"
    collection = irods_session.collections.create(collection_path)
    children = [
        irods_session.collections.create(collection_path + "/child"),
        irods_session.collections.create(collection_path + "/child/grandchild"),
        irods_session.data_objects.create(collection_path + "/child_object.txt"),
        irods_session.data_objects.create(collection_path + "/child/grandchild_object.txt")
    ]
    acls_list = acls.acls_from_dict(acls_dictB, collection_path)
    for acl_item in acls_list:
        irods_session.acls.set(acl_item, recursive=True)
    irods_session.acls.set(iRODSAccess("noinherit", collection_path), recursive=True)
    yield irods_session.collections.get(collection_path), children
    irods_session.collections.remove(collection_path, recurse=True, force=True)

@fixture(scope="module")
def collection_with_acls_B(irods_session, collection, acls_dictC):
    collection_path = f"{collection}/acls_test_collection_B"
    collection = irods_session.collections.create(collection_path)
    acls_list = acls.acls_from_dict(acls_dictC, collection_path)
    for acl_item in acls_list:
        irods_session.acls.set(acl_item)
    irods_session.acls.set(iRODSAccess("inherit", collection_path))
    yield irods_session.collections.get(collection_path)
    irods_session.collections.remove(collection_path, force=True)

def test_acls_to_dict_irods(irods_session, data_object_with_acls):
    acls_as_dict = acls.acls_to_dict(irods_session, data_object_with_acls)
    assert len(acls_as_dict) == 3
    assert acls_as_dict[TEST_PROJECT] == "read_object"
    assert acls_as_dict["public"] == "modify_object"
    assert acls_as_dict[irods_session.username] == "own"

def test_inherit_to_data_object_irods(irods_session, data_object_with_acls, collection_with_acls_B):
    obj_acls_dict = acls.acls_to_dict(irods_session, data_object_with_acls)
    assert obj_acls_dict[TEST_PROJECT] == "read_object", f"{TEST_PROJECT} must have read rights"
    assert obj_acls_dict["public"] == "modify_object", "public must have write rights"
    if TEST_ACL_USER2 != irods_session.username:
        assert TEST_ACL_USER2 not in obj_acls_dict, f"{TEST_ACL_USER2} should have no rights"
    acls.inherit_permissions(irods_session, data_object_with_acls, collection_with_acls_B)
    new_obj_acls_dict = acls.acls_to_dict(irods_session, data_object_with_acls)
    assert new_obj_acls_dict[TEST_PROJECT] == "own", f"{TEST_PROJECT} must have own rights"
    assert "public" not in new_obj_acls_dict, "public should have no rights"
    assert new_obj_acls_dict[TEST_ACL_USER2] == "modify_object", f"{TEST_ACL_USER2} must have write rights"

def test_inherit_to_collection_irods(irods_session, collections_with_acls_A, collection_with_acls_B, subtests):
    target_collection, children = collections_with_acls_A

    coll_acls_dictA = acls.acls_to_dict(irods_session, target_collection)
    assert coll_acls_dictA[TEST_PROJECT] == "read_object", f"{TEST_PROJECT} must have read rights"
    assert coll_acls_dictA["public"] == "modify_object", "public must have write rights"
    assert coll_acls_dictA[TEST_ACL_USER1] == "own", f"{TEST_ACL_USER1} must have own rights"
    if TEST_ACL_USER2 != irods_session.username:
        assert TEST_ACL_USER2 not in coll_acls_dictA, f"{TEST_ACL_USER2} should not have rights"
    assert not target_collection.inheritance
    assert collection_with_acls_B.inheritance
    acls.inherit_permissions(irods_session, target_collection, collection_with_acls_B)
    for item in [target_collection] + children:
        with subtests.test(message=item.path, item=item):
            item = item.manager.get(item.path)
            new_coll_acls_dict = acls.acls_to_dict(irods_session, item)
            assert new_coll_acls_dict[TEST_PROJECT] == "own", f"{TEST_PROJECT} must have own rights"
            assert "public" not in new_coll_acls_dict, "public should have no access"
            assert new_coll_acls_dict[TEST_ACL_USER2] == "modify_object", f"{TEST_ACL_USER2} should have write rights"
            if TEST_ACL_USER1 != irods_session.username:
                assert TEST_ACL_USER1 not in new_coll_acls_dict, f"{TEST_ACL_USER1} should have no access"
            if isinstance(item, iRODSCollection):
                assert item.inheritance
    
    