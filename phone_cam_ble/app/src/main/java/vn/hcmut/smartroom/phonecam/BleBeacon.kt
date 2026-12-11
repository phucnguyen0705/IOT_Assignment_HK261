package vn.hcmut.smartroom.phonecam

import android.annotation.SuppressLint
import android.bluetooth.BluetoothManager
import android.bluetooth.le.AdvertiseData
import android.bluetooth.le.AdvertisingSet
import android.bluetooth.le.AdvertisingSetCallback
import android.bluetooth.le.AdvertisingSetParameters
import android.content.Context
import kotlin.math.roundToInt

class BleBeacon(context: Context, private val onState: (String) -> Unit) {
    private val adapter = context.getSystemService(BluetoothManager::class.java)?.adapter
    private var set: AdvertisingSet? = null
    private var seq = 0

    private val callback = object : AdvertisingSetCallback() {
        override fun onAdvertisingSetStarted(s: AdvertisingSet?, txPower: Int, status: Int) {
            if (status == ADVERTISE_SUCCESS) {
                set = s
                onState("BLE: đang phát (tx $txPower dBm)")
            } else {
                onState("BLE: không phát được, mã lỗi $status")
            }
        }

        override fun onAdvertisingSetStopped(s: AdvertisingSet?) {
            set = null
            onState("BLE: đã dừng")
        }
    }

    @SuppressLint("MissingPermission")
    fun start(room: Int): Boolean {
        val adv = adapter?.takeIf { it.isEnabled }?.bluetoothLeAdvertiser
        if (adv == null) {
            onState("BLE: hãy bật Bluetooth (hoặc máy không hỗ trợ phát BLE)")
            return false
        }
        val params = AdvertisingSetParameters.Builder()
            .setLegacyMode(true)
            .setConnectable(false)
            .setScannable(false)
            .setInterval(AdvertisingSetParameters.INTERVAL_LOW)
            .setTxPowerLevel(AdvertisingSetParameters.TX_POWER_HIGH)
            .build()
        adv.startAdvertisingSet(params, data(room, 0f, 0, false), null, null, null, callback)
        return true
    }

    @SuppressLint("MissingPermission")
    fun update(room: Int, motion: Float, people: Int, cameraOk: Boolean) {
        seq = (seq + 1) and 0xFF
        set?.setAdvertisingData(data(room, motion, people, cameraOk))
    }

    @SuppressLint("MissingPermission")
    fun stop() {
        adapter?.bluetoothLeAdvertiser?.stopAdvertisingSet(callback)
        set = null
    }

    private fun data(room: Int, motion: Float, people: Int, cameraOk: Boolean): AdvertiseData {
        val m = (motion * 100).roundToInt().coerceIn(0, 65535)
        val payload = byteArrayOf(
            0x53, 0x52, 1,
            room.coerceIn(0, 9).toByte(),
            seq.toByte(),
            (m and 0xFF).toByte(), (m shr 8).toByte(),
            people.coerceIn(0, 99).toByte(),
            (if (cameraOk) 1 else 0).toByte(),
        )
        return AdvertiseData.Builder()
            .setIncludeDeviceName(false)
            .setIncludeTxPowerLevel(false)
            .addManufacturerData(0xFFFF, payload)
            .build()
    }
}
