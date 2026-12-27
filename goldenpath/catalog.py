"""Print a Backstage Component from one metadata record. Do not call Backstage."""
import yaml
from .tags import _prometheus_key, tag_map

def catalog_document(meta):
    """Return catalog-info.yaml. Label values stay as they are in project.yaml."""
    labels = {_prometheus_key(key): value for key, value in tag_map(meta).items()}
    document = {
        "apiVersion": "backstage.io/v1alpha1",
        "kind": "Component",
        "metadata": {"name": meta["name"], "labels": labels},
        "spec": {
            "type": meta["template"],
            "lifecycle": meta["environment"],
            "owner": meta["owner"],
        },
    }
    return yaml.safe_dump(document, sort_keys=False)
