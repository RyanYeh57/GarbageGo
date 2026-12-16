package com.garbagego.app.data

import android.Manifest
import android.annotation.SuppressLint
import android.content.Context
import android.content.pm.PackageManager
import android.location.Location
import android.location.LocationManager
import android.os.CancellationSignal
import androidx.core.content.ContextCompat
import androidx.core.content.getSystemService
import androidx.core.location.LocationManagerCompat
import kotlin.coroutines.resume
import kotlin.time.Duration.Companion.seconds
import kotlinx.coroutines.flow.channelFlow
import kotlinx.coroutines.flow.firstOrNull
import kotlinx.coroutines.launch
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withTimeoutOrNull

interface LocationProvider {
    fun hasPermission(): Boolean

    /** 目前位置；沒權限、定位關閉或 15 秒內抓不到時是 null。 */
    suspend fun current(): Origin?
}

class SystemLocationProvider(private val context: Context) : LocationProvider {

    private fun granted(permission: String) =
        ContextCompat.checkSelfPermission(context, permission) == PackageManager.PERMISSION_GRANTED

    override fun hasPermission() =
        granted(Manifest.permission.ACCESS_COARSE_LOCATION) || granted(Manifest.permission.ACCESS_FINE_LOCATION)

    override suspend fun current(): Origin? {
        if (!hasPermission()) return null
        val manager = context.getSystemService<LocationManager>() ?: return null
        val providers = buildList {
            add(LocationManager.NETWORK_PROVIDER)
            if (granted(Manifest.permission.ACCESS_FINE_LOCATION)) add(LocationManager.GPS_PROVIDER)
        }.filter { LocationManagerCompat.hasProvider(manager, it) && manager.isProviderEnabled(it) }
        // 網路定位快、GPS 準，兩個一起等，先到先用；拿到後 flow 結束，另一個會被取消。
        val location = withTimeoutOrNull(15.seconds) {
            channelFlow {
                for (provider in providers) launch { manager.currentLocation(provider)?.let { send(it) } }
            }.firstOrNull()
        }
        return location?.let { Origin(it.latitude, it.longitude) }
    }

    @SuppressLint("MissingPermission") // current() 已經檢查過權限
    private suspend fun LocationManager.currentLocation(provider: String): Location? =
        suspendCancellableCoroutine { continuation ->
            val signal = CancellationSignal()
            continuation.invokeOnCancellation { signal.cancel() }
            LocationManagerCompat.getCurrentLocation(
                this,
                provider,
                signal,
                ContextCompat.getMainExecutor(context),
            ) { if (continuation.isActive) continuation.resume(it) }
        }
}
