*** Settings ***
Documentation       End-to-end integration test suite for the ns8-okd NethServer 8 module.
...                 Covers single-node install, configuration, OKD Web Console & Dex OIDC discovery,
...                 k3s node readiness, OLM CRDs, *.apps.* Ingress routing via NS8 Traefik,
...                 optional multi-node worker join/drain, backup dump/cleanup, and clean removal.
Library             SSHLibrary
Library             Collections
Library             String
Library             OperatingSystem
Suite Setup         Connect To NS8 Node
Suite Teardown      Close All Connections

*** Variables ***
${NODE_ADDR}            127.0.0.1
${SSH_USER}             root
${SSH_PORT}             22
${SSH_KEYFILE}          %{HOME}/.ssh/id_ed25519
${IMAGE_URL}            ghcr.io/bls-isp/okd:latest
${OKD_HOST}             okd.test.local
${APPS_DOMAIN}          apps.okd.test.local
${WORKER_NODE_ID}       ${EMPTY}
${MID}                  ${EMPTY}
${WORKER_MID}           ${EMPTY}

*** Keywords ***
Connect To NS8 Node
    Open Connection    ${NODE_ADDR}    port=${SSH_PORT}
    Login With Public Key    ${SSH_USER}    ${SSH_KEYFILE}

Run Remote Command
    [Arguments]    ${cmd}
    ${stdout}    ${stderr}    ${rc} =    Execute Command    ${cmd}    return_stdout=True    return_stderr=True    return_rc=True
    Log    STDOUT:\n${stdout}
    Log    STDERR:\n${stderr}
    Should Be Equal As Integers    ${rc}    0    Command failed (${rc}): ${cmd}\nSTDERR: ${stderr}
    RETURN    ${stdout}

*** Test Cases ***
Install OKD Control Plane Module
    [Documentation]    Install ns8-okd on node 1 via NS8 add-module and record module_id.
    ${out} =    Run Remote Command    add-module ${IMAGE_URL} 1
    ${data} =    Evaluate    json.loads('''${out}''')    modules=json
    Dictionary Should Contain Key    ${data}    module_id
    Set Suite Variable    ${MID}    ${data['module_id']}
    Should Start With    ${MID}    okd

Configure OKD Control Plane
    [Documentation]    Configure the control plane with server role, console host, wildcard apps domain, and NFS enabled.
    ${payload} =    Set Variable    {"role":"server","host":"${OKD_HOST}","apps_domain":"${APPS_DOMAIN}","lets_encrypt":false,"http2https":true,"user_domain":"","admin_group":"Domain Admins","nfs_enabled":true,"external_api_enabled":false}
    Run Remote Command    api-cli run module/${MID}/configure-module --data '${payload}'

Verify Configuration And Secret Redaction
    [Documentation]    Ensure get-configuration returns expected fields and never exposes secrets.
    ${out} =    Run Remote Command    api-cli run module/${MID}/get-configuration
    ${cfg} =    Evaluate    json.loads('''${out}''')    modules=json
    Should Be Equal As Strings    ${cfg['role']}    server
    Should Be True    ${cfg['configured']}
    Should Be Equal As Strings    ${cfg['host']}    ${OKD_HOST}
    Should Be Equal As Strings    ${cfg['apps_domain']}    ${APPS_DOMAIN}
    Dictionary Should Not Contain Key    ${cfg}    local_admin_password
    Dictionary Should Not Contain Key    ${cfg}    join_token
    Dictionary Should Not Contain Key    ${cfg}    k3s_token
    ${secrets_mode} =    Run Remote Command    stat -c '%a' /var/lib/nethserver/${MID}/state/secrets.env
    Should Be Equal As Strings    ${secrets_mode.strip()}    600

Verify OKD Console And Dex OIDC Discovery
    [Documentation]    Verify OKD Web Console returns HTTP 200 and Dex serves OIDC discovery at /dex.
    ${console_code} =    Run Remote Command
    ...    curl -ksS -o /dev/null -w '%{http_code}' --resolve ${OKD_HOST}:443:127.0.0.1 https://${OKD_HOST}/
    Should Match Regexp    ${console_code}    ^(200|302|303)$

    ${oidc_out} =    Run Remote Command
    ...    curl -ksSf --resolve ${OKD_HOST}:443:127.0.0.1 https://${OKD_HOST}/dex/.well-known/openid-configuration
    ${oidc} =    Evaluate    json.loads('''${oidc_out}''')    modules=json
    Should Be Equal As Strings    ${oidc['issuer']}    https://${OKD_HOST}/dex
    Dictionary Should Contain Key    ${oidc}    authorization_endpoint
    Dictionary Should Contain Key    ${oidc}    token_endpoint

Verify Kubernetes Node Ready OLM CRDs And Credentials
    [Documentation]    Verify k3s node is Ready, OLM CRDs exist, NFS StorageClass is present, and credentials/kubeconfig are retrievable.
    ${nodes_out} =    Run Remote Command    api-cli run module/${MID}/get-cluster-nodes
    ${nodes_data} =    Evaluate    json.loads('''${nodes_out}''')    modules=json
    ${node_count} =    Get Length    ${nodes_data['nodes']}
    Should Be True    ${node_count} >= 1
    Should Be Equal As Strings    ${nodes_data['nodes'][0]['status']}    Ready

    ${crd_check} =    Run Remote Command
    ...    podman exec ${MID}-k3s kubectl get crd subscriptions.operators.coreos.com clusterserviceversions.operators.coreos.com -o name
    Should Contain    ${crd_check}    subscriptions.operators.coreos.com

    ${sc_check} =    Run Remote Command
    ...    podman exec ${MID}-k3s kubectl get storageclass okd-nfs-rwx -o name
    Should Contain    ${sc_check}    okd-nfs-rwx

    ${creds_out} =    Run Remote Command    api-cli run module/${MID}/get-credentials
    ${creds} =    Evaluate    json.loads('''${creds_out}''')    modules=json
    Should Not Be Empty    ${creds['local_admin_user']}
    Should Not Be Empty    ${creds['local_admin_password']}
    Should Not Be Empty    ${creds['join_token']}
    Should Contain    ${creds['kubeconfig']}    apiVersion: v1
    Should Contain    ${creds['kubeconfig']}    clusters:

Verify Sample Ingress App Under Wildcard Apps Domain
    [Documentation]    Deploy a sample HTTP pod with an Ingress for demo.${APPS_DOMAIN} and verify access through NS8 Traefik.
    ${manifest} =    Catenate    SEPARATOR=\n
    ...    apiVersion: v1
    ...    kind: Namespace
    ...    metadata:
    ...      name: e2e-smoke
    ...    ---
    ...    apiVersion: apps/v1
    ...    kind: Deployment
    ...    metadata:
    ...      name: hello
    ...      namespace: e2e-smoke
    ...    spec:
    ...      replicas: 1
    ...      selector:
    ...        matchLabels:
    ...          app: hello
    ...      template:
    ...        metadata:
    ...          labels:
    ...            app: hello
    ...        spec:
    ...          containers:
    ...            - name: web
    ...              image: docker.io/library/nginx:1.27-alpine
    ...              ports:
    ...                - containerPort: 80
    ...    ---
    ...    apiVersion: v1
    ...    kind: Service
    ...    metadata:
    ...      name: hello
    ...      namespace: e2e-smoke
    ...    spec:
    ...      selector:
    ...        app: hello
    ...      ports:
    ...        - port: 80
    ...          targetPort: 80
    ...    ---
    ...    apiVersion: networking.k8s.io/v1
    ...    kind: Ingress
    ...    metadata:
    ...      name: hello
    ...      namespace: e2e-smoke
    ...    spec:
    ...      ingressClassName: nginx
    ...      rules:
    ...        - host: demo.${APPS_DOMAIN}
    ...          http:
    ...            paths:
    ...              - path: /
    ...                pathType: Prefix
    ...                backend:
    ...                  service:
    ...                    name: hello
    ...                    port:
    ...                      number: 80
    Run Remote Command    cat <<'EOF' | podman exec -i ${MID}-k3s kubectl apply -f -\n${manifest}\nEOF
    Run Remote Command    podman exec ${MID}-k3s kubectl -n e2e-smoke rollout status deployment/hello --timeout=120s
    ${body} =    Run Remote Command
    ...    curl -ksSf --retry 10 --retry-delay 3 --resolve demo.${APPS_DOMAIN}:443:127.0.0.1 https://demo.${APPS_DOMAIN}/
    Should Contain    ${body}    Welcome to nginx
    [Teardown]    Execute Command    podman exec ${MID}-k3s kubectl delete namespace e2e-smoke --ignore-not-found=true

Verify Optional Multi-Node Worker Join And Drain
    [Documentation]    If WORKER_NODE_ID is provided, install a worker module, join it over wg0, drain it, and remove it.
    Skip If    '${WORKER_NODE_ID}' == '${EMPTY}'    WORKER_NODE_ID not set; skipping multi-node worker E2E test.
    ${creds_out} =    Run Remote Command    api-cli run module/${MID}/get-credentials
    ${creds} =    Evaluate    json.loads('''${creds_out}''')    modules=json

    ${worker_add} =    Run Remote Command    add-module ${IMAGE_URL} ${WORKER_NODE_ID}
    ${worker_data} =    Evaluate    json.loads('''${worker_add}''')    modules=json
    Set Suite Variable    ${WORKER_MID}    ${worker_data['module_id']}

    ${agent_payload} =    Evaluate
    ...    json.dumps({"role":"agent","server_module_id":"${MID}","server_url":"${creds['server_url']}","join_token":"${creds['join_token']}"})
    ...    modules=json
    Run Remote Command    api-cli run module/${WORKER_MID}/configure-module --data '${agent_payload}'

    ${nodes_out} =    Run Remote Command    api-cli run module/${MID}/get-cluster-nodes
    ${nodes_data} =    Evaluate    json.loads('''${nodes_out}''')    modules=json
    ${node_count} =    Get Length    ${nodes_data['nodes']}
    Should Be True    ${node_count} >= 2

    ${worker_name} =    Evaluate
    ...    next(n['name'] for n in json.loads('''${nodes_out}''')['nodes'] if n.get('k8s_role') != 'control-plane')
    ...    modules=json
    Run Remote Command    api-cli run module/${MID}/drain-node --data '{"node_name":"${worker_name}"}'
    Run Remote Command    remove-module --no-preserve ${WORKER_MID}

Verify Backup State Dump And Cleanup
    [Documentation]    Verify module-dump-state creates a consistent SQLite snapshot and module-cleanup-state cleans it up.
    Run Remote Command    runagent -m ${MID} module-dump-state
    ${integrity} =    Run Remote Command
    ...    python3 -c "import sqlite3; c=sqlite3.connect('/var/lib/nethserver/${MID}/state/backup/k3s-state.db'); print(c.execute('PRAGMA integrity_check').fetchone()[0])"
    Should Be Equal As Strings    ${integrity.strip()}    ok
    Run Remote Command    runagent -m ${MID} module-cleanup-state
    ${rc} =    Execute Command    test ! -e /var/lib/nethserver/${MID}/state/backup/k3s-state.db    return_stdout=False    return_rc=True
    Should Be Equal As Integers    ${rc}    0

Remove OKD Control Plane Cleanly
    [Documentation]    Remove the control plane module and verify no residual systemd units or containers remain.
    Run Remote Command    remove-module --no-preserve ${MID}
    ${units} =    Run Remote Command    bash -c "ls /etc/systemd/system/${MID}-*.service 2>/dev/null || true"
    Should Be Empty    ${units.strip()}
    ${containers} =    Run Remote Command    bash -c "podman ps -a --format '{{.Names}}' | grep '^${MID}-' || true"
    Should Be Empty    ${containers.strip()}
    ${apps_yml} =    Run Remote Command    bash -c "ls /home/traefik*/.config/state/configs/${MID}-apps.yml 2>/dev/null || true"
    Should Be Empty    ${apps_yml.strip()}
