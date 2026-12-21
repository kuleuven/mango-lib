import json
import uuid
from pathlib import Path
import functools
from pytest_cases import parametrize
import os
import pathlib
from irods.data_object import iRODSDataObject
from irods.collection import iRODSCollection

from mango_lib.archive import mango_package, mango_tar

INPUT_DATA = Path("tests/archive/input_data")
CASES_JSON = Path("tests/archive/test_mango_tar_cases.json")
MANGO_TEST_COLLECTION = os.getenv("TEST_MANGO_TAR_COLLECTION")


with open(CASES_JSON) as file:
    cases = json.load(file)
    local_cases = [case for case in cases if "local" in case["input_data_location"]]
    irods_cases = [case for case in cases if "irods" in case["input_data_location"]]


def get_files(session, contract, rel_path, return_raw_file=True):
    with contract.open() as f:
        for line in f.readlines():
            file = session.data_objects.get(line.strip().decode())
            if return_raw_file:
                try:
                    yield file
                except Exception as e:
                    print(e)         
            else:
                yield mango_tar.iRODSInputItem(
                    file,
                    needs_checksum=True,
                    rel_path=rel_path,
                    prefix="",         # f"{dataset}/bag/data",
                    alt_prefix="",               
              )              


def get_collections(session, contract, rel_path, return_raw_file=True):
    with contract.open() as f:
        for line in f.readlines():
            folder = session.collections.get(line.strip().decode())
            if return_raw_file:
                yield folder
            else:
                yield mango_tar.iRODSInputItem(
                    folder,
                    rel_path=rel_path,
                    prefix="",        # f"{dataset}/bag/data",
                    alt_prefix="",
                )


def error_on_file_name(
    orchestrator: mango_tar.TarOrchestrator,
    item: mango_tar.iRODSInputItem,
):
    if "file_$.txt" in item.name or "file_6.txt" in item.name:
        raise IOError(str(item.path))


@parametrize("case", local_cases, idgen=lambda case: case["name"])
def case_tar_local_to_local(case, tmp_path):
    """Create a local tar with local input data."""

    output_tar = tmp_path / "output_tar.tar"
    input_folder = INPUT_DATA / case["input_data"]
    manifest = INPUT_DATA / case["manifest"]

    file_generator = (
        mango_tar.FileInputItem(
            directory / filename,
        )
        for directory, _, filenames in input_folder.walk()
        for filename in filenames
    )
    orchestrator = mango_tar.TarOrchestrator()

    with output_tar.open("wb") as dest_tar:
        mango_tar.create_tar_from_iterators_and_orchestrator(
            object_iterator=file_generator,
            collection_iterator=[],
            dest_tar=dest_tar,
            orchestrator=orchestrator,
        )

    yield output_tar, manifest


@parametrize("case", local_cases, idgen=lambda case: case["name"])
def case_tar_local_to_irods(case, irods_session):
    """Create a tar in iRODS with local input data"""

    coll = irods_session.collections.create(
        f"/{irods_session.zone}/home/public/{uuid.uuid4()}"
    )
    tarfile = irods_session.data_objects.create(coll.path + "/test_fromlocal.tar")
    input_folder = INPUT_DATA / case["input_data"]
    manifest = INPUT_DATA / case["manifest"]

    file_generator = (
        mango_tar.FileInputItem(
            directory / filename,
        )
        for directory, _, filenames in input_folder.walk()
        for filename in filenames
    )

    orchestrator = mango_tar.TarOrchestrator()

    with tarfile.open("w") as dest_tar:
        mango_tar.create_tar_from_iterators_and_orchestrator(
            object_iterator=file_generator,
            collection_iterator=[],
            dest_tar=dest_tar,
            orchestrator=orchestrator,
        )

    yield tarfile, manifest
    irods_session.collections.remove(coll.path, recursive=True)


@parametrize("case", irods_cases, idgen=lambda case: case["name"])
def case_tar_irods_to_irods(case, irods_session, test_collection):
    """Create a tar in iRODS with input data in iRODS"""

    coll = irods_session.collections.create(
        f"/{irods_session.zone}/home/public/{uuid.uuid4()}"
    )
    tarfile = irods_session.data_objects.create(coll.path + "/test_fromirods.tar")

    input_data = f"{test_collection}/{case['input_data']}"

    input_data_irods = irods_session.collections.get(input_data)
    file_generator = (
        mango_tar.iRODSInputItem(
            data_object,
        )
        for _, _, data_objects in input_data_irods.walk()
        for data_object in data_objects
    )

    orchestrator = mango_tar.TarOrchestrator()

    with tarfile.open("w") as dest_tar:
        mango_tar.create_tar_from_iterators_and_orchestrator(
            object_iterator=file_generator,
            collection_iterator=[],
            dest_tar=dest_tar,
            orchestrator=orchestrator,
        )

    yield tarfile, f"{test_collection}/{case['manifest']}"
    # irods_session.collections.remove(coll.path, recursive=True)


@parametrize("case", irods_cases, idgen=lambda case: case["name"])
def case_package_irods_to_irods(case, irods_session, test_collection, tmp_path):
    """Create a packaged dataset in iRODS with input data in iRODS"""

    coll = irods_session.collections.create(
        f"/{irods_session.zone}/home/public/{uuid.uuid4()}"
    )
    package = irods_session.data_objects.create(coll.path + "/package.tar")
    package_path = Path(package.path)
    parent_collection = str(package_path.parent)

    input_data = f"{test_collection}/{case['input_data']}"
    # create_contract_irods(irods_session, input_data, contract)

    contract_data_objects = irods_session.data_objects.get(
        f"{test_collection}/{case['name']}/list_of_files.txt"
    )

    contract_collections = irods_session.data_objects.get(
        f"{test_collection}/{case['name']}/list_of_directories.txt"
    )

    if not irods_session.collections.exists(parent_collection):
        irods_session.collections.create(parent_collection)

    _restart_output, _orchestrator = mango_package.package_dataset(
        file_iterator=get_files(irods_session, contract_data_objects, input_data, return_raw_file=True ),
        dest_tar_object=package,
        base_path=input_data,
        dataset_name=case["name"],
        folder_iterator=get_collections(irods_session, contract_collections, input_data, return_raw_file=True),
        local_folder=tmp_path,
        return_orchestrator=True,
    )

    yield package, f"{test_collection}/{case['manifest']}", case["name"]
    irods_session.collections.remove(coll.path, recursive=True)



@parametrize("irods_case", irods_cases, idgen=lambda irods_case: irods_case["name"])
def case_restartable_tar_1(irods_case, irods_session, test_collection, tmp_path):
    """Create a tar in iRODS, simulate a crash, create last_good_write_file locally"""

    # create the collection in iRODS
    coll = irods_session.collections.create(
        f"/{irods_session.zone}/home/public/restartable_{irods_case["name"]}"
    )
    # create the tar object
    dest_tar_object = irods_session.data_objects.create(coll.path + "/package.tar")

    # path for local last_good_write.json
    last_good_write_path = tmp_path / irods_case["name"] 

    # make sure file exist to write last_good_write
    last_good_write_path.mkdir(exist_ok=True, parents=True)

    # path to input_data in irods
    input_data = f"{test_collection}/{irods_case['input_data']}"



    # get contracts 
    contract_data_objects = irods_session.data_objects.get(
        f"{test_collection}/{irods_case['name']}/list_of_files.txt"
    )
    contract_collections = irods_session.data_objects.get(
        f"{test_collection}/{irods_case['name']}/list_of_directories.txt"
    )

    # create orchestrator and add callback for error
    orchestrator = mango_tar.TarOrchestrator()
    orchestrator.add_callback("file_end", "error-on-file-name", error_on_file_name)

    # create iterators and parse them 
    file_iterator = get_files(irods_session, contract_data_objects, input_data, return_raw_file=False, )
    folder_iterator = get_collections(irods_session, contract_collections, input_data, return_raw_file=False)


    # start the tar!
    restart_output = mango_tar.restartable_tar(
            object_iterator= file_iterator,
            collection_iterator=folder_iterator,
            dest_tar_object=dest_tar_object,
            orchestrator= orchestrator,
            last_good_write= None,
            local_folder=last_good_write_path,
        )

    last_good_write_file = f"{irods_case["last_good_write_path"]}"

    yield dest_tar_object, restart_output, last_good_write_file
    irods_session.collections.remove(coll.path, recursive=True)


@parametrize("irods_case", irods_cases, idgen=lambda irods_case: irods_case["name"])
def case_restartable_tar_2(irods_case, irods_session, test_collection, tmp_path):
    """Create a finished tar based on unfishinised tar & last good write information"""

    test_collection_irods = irods_session.collections.get(test_collection)
    parent_path = str(Path(test_collection_irods.path).parent)
    parent_coll = irods_session.collections.get(parent_path)

    # create a collection to write to
    dest_tar_collection = irods_session.collections.create(
        f"/{parent_coll.path}/{irods_case['name']}_tar"
    )

    # get the "mocked" tar from the input data and copy it 
    irods_session.data_objects.copy(
        f"{test_collection}/{irods_case["name"]}/package.tar",
        f"{dest_tar_collection.path}/package.tar"
    )

    dest_tar_object = irods_session.data_objects.get(dest_tar_collection.path + "/package.tar")

    # create "mocked" last good write json locally 
    last_good_write = irods_case["last_good_write_json"]
    last_good_write["path"] = f"{test_collection}{irods_case["last_good_write_path"]}"
    with open(tmp_path / "last_good_write.json", "w") as f:
        json.dump(last_good_write, f)

    
    # path to input data in irods 
    input_data = f"{test_collection}/{irods_case['input_data']}"

    # get contracts from irods
    contract_data_objects = irods_session.data_objects.get(
        f"{test_collection}/{irods_case['name']}/list_of_files.txt"
    )
    contract_collections = irods_session.data_objects.get(
        f"{test_collection}/{irods_case['name']}/list_of_directories.txt"
    )

    # use contracts for iterators 
    file_iterator = get_files(irods_session, contract_data_objects, input_data, return_raw_file=False)
    folder_iterator = get_collections(irods_session, contract_collections, input_data, return_raw_file=False)


    # start the tarring!
    restart_output = mango_tar.restartable_tar(
            object_iterator= file_iterator,
            collection_iterator=folder_iterator,
            dest_tar_object=dest_tar_object,
            last_good_write= tmp_path / "last_good_write.json" ,
            local_folder=tmp_path,
        )

    yield dest_tar_object, restart_output
    irods_session.collections.remove(dest_tar_collection.path, recursive=True) # remove the collections



