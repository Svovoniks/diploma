param(
    [string]$Namespace = "traffic",
    [int]$FrontendPort = 5173,
    [int]$BackendPort = 8000,
    [int]$MediaMtxRtspPort = 8554,
    [int]$MediaMtxHlsPort = 8888,
    [int]$MediaMtxWebRtcHttpPort = 8889,
    [int]$MediaMtxWebRtcTcpPort = 8189
)

$ErrorActionPreference = "Stop"

$forwards = @(
    @{
        Name = "frontend"
        Args = @("port-forward", "-n", $Namespace, "svc/frontend-nodeport", "${FrontendPort}:80")
        Url = "http://localhost:${FrontendPort}"
    },
    @{
        Name = "backend"
        Args = @("port-forward", "-n", $Namespace, "svc/backend", "${BackendPort}:8000")
        Url = "http://localhost:${BackendPort}/api/health"
    },
    @{
        Name = "mediamtx-rtsp"
        Args = @("port-forward", "-n", $Namespace, "svc/mediamtx-nodeport", "${MediaMtxRtspPort}:8554")
        Url = "rtsp://localhost:${MediaMtxRtspPort}"
    },
    @{
        Name = "mediamtx-hls"
        Args = @("port-forward", "-n", $Namespace, "svc/mediamtx-nodeport", "${MediaMtxHlsPort}:8888")
        Url = "http://localhost:${MediaMtxHlsPort}"
    },
    @{
        Name = "mediamtx-webrtc-http"
        Args = @("port-forward", "-n", $Namespace, "svc/mediamtx-nodeport", "${MediaMtxWebRtcHttpPort}:8889")
        Url = "http://localhost:${MediaMtxWebRtcHttpPort}"
    },
    @{
        Name = "mediamtx-webrtc-tcp"
        Args = @("port-forward", "-n", $Namespace, "svc/mediamtx-nodeport", "${MediaMtxWebRtcTcpPort}:8188")
        Url = "tcp://localhost:${MediaMtxWebRtcTcpPort}"
    }
)

$processes = @()

try {
    foreach ($forward in $forwards) {
        $processes += Start-Process -FilePath "kubectl" -ArgumentList $forward.Args -WindowStyle Hidden -PassThru
    }

    Start-Sleep -Seconds 2

    Write-Host ""
    Write-Host "Kubernetes ports are forwarded to localhost. Keep this window open."
    Write-Host ""
    foreach ($forward in $forwards) {
        Write-Host ("{0,-22} {1}" -f $forward.Name, $forward.Url)
    }
    Write-Host ""
    Write-Host "Press Ctrl+C to stop forwarding."
    Write-Host ""

    while ($true) {
        foreach ($process in $processes) {
            if ($process.HasExited) {
                throw "Port-forward process exited unexpectedly: pid=$($process.Id)"
            }
        }
        Start-Sleep -Seconds 1
    }
}
finally {
    foreach ($process in $processes) {
        if ($process -and -not $process.HasExited) {
            Stop-Process -Id $process.Id -Force -ErrorAction SilentlyContinue
        }
    }
}
