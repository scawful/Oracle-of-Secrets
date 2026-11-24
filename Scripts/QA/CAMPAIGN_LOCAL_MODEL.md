# Cached vision model for Campaign Play

Load the cached Qwen3.5-2B-4bit MLX snapshot under a temporary LM Studio identifier. Campaign Play uses `http://127.0.0.1:1234/v1` with model `oracle-campaign-vision-2b-20261124`. The same endpoint and model work for a local judge called through `campaign_model.chat_json`.

## Start

On the Oracle Mac, use the running local LM Studio server with the installed MLX runtime. LM Studio's configured models directory is `$HOME/models`. Check that `lms` is on your path and that `curl --noproxy '*' --fail --max-time 2 http://127.0.0.1:1234/v1/models` succeeds. If the model snapshot or the server is unavailable, stop here.

Run this in Bash or Zsh. Keep the same shell for cleanup.

```sh
OOS_CAMPAIGN_MODEL=oracle-campaign-vision-2b-20261124
OOS_CAMPAIGN_ENDPOINT=http://127.0.0.1:1234/v1
OOS_CAMPAIGN_SNAPSHOT="$HOME/.cache/huggingface/hub/models--mlx-community--Qwen3.5-2B-4bit/snapshots/674aaa7240b91e8012fcad5d791b7dfe5ba90207"
OOS_CAMPAIGN_REGISTRATION="$HOME/models/mlx/$OOS_CAMPAIGN_MODEL"

(
    set -e
    test -r "$OOS_CAMPAIGN_SNAPSHOT/model.safetensors"
    test -r "$OOS_CAMPAIGN_SNAPSHOT/config.json"
    test -r "$OOS_CAMPAIGN_SNAPSHOT/processor_config.json"
    mkdir "$OOS_CAMPAIGN_REGISTRATION"
    for model_file in "$OOS_CAMPAIGN_SNAPSHOT"/*; do
        ln -s "$model_file" "$OOS_CAMPAIGN_REGISTRATION/${model_file##*/}"
    done
    lms load "$OOS_CAMPAIGN_MODEL" --identifier "$OOS_CAMPAIGN_MODEL" \
        --context-length 4096 --parallel 1 --ttl 1800 --yes
)
```

LM Studio discovers the real registration directory with individual file symlinks. A symlink to the entire snapshot directory was invisible to its model scanner. The files stay in the Hugging Face cache. The observed load took 6.7 seconds and used 1.63 GiB. If registration or loading fails after `mkdir`, use the cleanup section for that directory before retrying.

Check that the exact identifier is loaded and that LM Studio reports vision support.

```sh
curl --noproxy '*' --fail --silent --show-error --max-time 2 \
    http://127.0.0.1:1234/api/v1/models |
    python3 -c '
import json, sys
model_id = sys.argv[1]
for model in json.load(sys.stdin)["models"]:
    if model["key"] == model_id and model["capabilities"].get("vision"):
        for instance in model["loaded_instances"]:
            if instance["id"] == model_id:
                print(f"{model_id} is loaded with vision")
                raise SystemExit(0)
raise SystemExit("The scoped vision model is not loaded.")
' "$OOS_CAMPAIGN_MODEL"
```

## Use

From the Oracle checkout, use an exact input ROM path and a fresh output directory.

```sh
python3 Scripts/QA/campaign_play.py --rom /absolute/path/to/input.sfc \
    --out /absolute/path/to/fresh-run --mode model --perception vision \
    --endpoint "$OOS_CAMPAIGN_ENDPOINT" --model "$OOS_CAMPAIGN_MODEL"
```

Use the same endpoint and model for the judge. Run play and judge sequentially on this single-slot instance.

## Clean up

After play and judge have finished, verify ownership of the registration, unload the named instance if it is still resident, and remove the matching links. The 30-minute idle TTL can unload the model before cleanup.

```sh
(
    set -e
    test -d "$OOS_CAMPAIGN_REGISTRATION"
    test ! -L "$OOS_CAMPAIGN_REGISTRATION"
    set -- "$OOS_CAMPAIGN_REGISTRATION"/*
    for model_link do
        test -L "$model_link"
        test "$(readlink "$model_link")" = "$OOS_CAMPAIGN_SNAPSHOT/${model_link##*/}"
    done
    loaded_json=$(lms ps --json)
    if printf '%s\n' "$loaded_json" | python3 -c '
import json, sys
raise SystemExit(not any(row["identifier"] == sys.argv[1] for row in json.load(sys.stdin)))
' "$OOS_CAMPAIGN_MODEL"; then
        lms unload "$OOS_CAMPAIGN_MODEL"
    fi
    for model_link do
        unlink "$model_link"
    done
    rmdir "$OOS_CAMPAIGN_REGISTRATION"
)
```

Run `lms ps` and `lms ls` to confirm the scoped identifier is absent. The server and other models stay available.
