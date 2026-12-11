package vn.hcmut.smartroom.phonecam

import android.Manifest
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.os.SystemClock
import android.view.WindowManager
import android.widget.Button
import android.widget.EditText
import android.widget.TextView
import androidx.activity.result.contract.ActivityResultContracts
import androidx.annotation.OptIn
import androidx.appcompat.app.AppCompatActivity
import androidx.camera.core.CameraSelector
import androidx.camera.core.ExperimentalGetImage
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.ImageProxy
import androidx.camera.core.Preview
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.core.content.ContextCompat
import com.google.mlkit.vision.common.InputImage
import com.google.mlkit.vision.face.FaceDetection
import com.google.mlkit.vision.face.FaceDetectorOptions
import java.util.concurrent.Executors

class MainActivity : AppCompatActivity() {
    companion object {
        const val PERIOD_MS = 2000L
        const val COUNT_WINDOW = 3
    }

    private lateinit var preview: PreviewView
    private lateinit var status: TextView
    private lateinit var roomInput: EditText
    private lateinit var toggle: Button
    private lateinit var beacon: BleBeacon

    private val analysisExecutor = Executors.newSingleThreadExecutor()
    private val motion = MotionMeter()
    private val faces = FaceDetection.getClient(
        FaceDetectorOptions.Builder()
            .setPerformanceMode(FaceDetectorOptions.PERFORMANCE_MODE_FAST)
            .setMinFaceSize(0.08f)
            .build()
    )
    private var cameraProvider: ProcessCameraProvider? = null
    @Volatile private var running = false
    private var room = 2
    private var lastSampleMs = 0L
    private val counts = ArrayDeque<Int>()
    @Volatile private var bleState = "BLE: chưa phát"

    private val permissions = buildList {
        add(Manifest.permission.CAMERA)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) add(Manifest.permission.BLUETOOTH_ADVERTISE)
    }.toTypedArray()

    private val askPermissions =
        registerForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { r ->
            if (r.values.all { it }) start() else status.text = "Cần quyền Camera và Thiết bị lân cận (Bluetooth)"
        }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        preview = findViewById(R.id.preview)
        status = findViewById(R.id.status)
        roomInput = findViewById(R.id.room)
        toggle = findViewById(R.id.toggle)
        beacon = BleBeacon(this) { s ->
            bleState = s
            runOnUiThread { status.text = s }
        }
        toggle.setOnClickListener {
            when {
                running -> stop()
                permissions.all { granted(it) } -> start()
                else -> askPermissions.launch(permissions)
            }
        }
    }

    private fun granted(p: String) = ContextCompat.checkSelfPermission(this, p) == PackageManager.PERMISSION_GRANTED

    private fun start() {
        room = roomInput.text.toString().toIntOrNull()?.coerceIn(0, 9) ?: 2
        if (!beacon.start(room)) return
        running = true
        toggle.text = "Dừng"
        roomInput.isEnabled = false
        motion.reset()
        counts.clear()
        val future = ProcessCameraProvider.getInstance(this)
        future.addListener({
            val provider = future.get()
            cameraProvider = provider
            val pv = Preview.Builder().build().also { it.surfaceProvider = preview.surfaceProvider }
            val analysis = ImageAnalysis.Builder()
                .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                .build()
            analysis.setAnalyzer(analysisExecutor) { img -> analyze(img) }
            provider.unbindAll()
            provider.bindToLifecycle(this, CameraSelector.DEFAULT_BACK_CAMERA, pv, analysis)
        }, ContextCompat.getMainExecutor(this))
    }

    private fun stop() {
        running = false
        cameraProvider?.unbindAll()
        beacon.update(room, 0f, 0, false)
        beacon.stop()
        toggle.text = "Bắt đầu"
        roomInput.isEnabled = true
    }

    @OptIn(ExperimentalGetImage::class)
    private fun analyze(img: ImageProxy) {
        val now = SystemClock.elapsedRealtime()
        val media = img.image
        if (!running || media == null || now - lastSampleMs < PERIOD_MS) {
            img.close()
            return
        }
        lastSampleMs = now
        val m = motion.update(img)
        if (m == null) {
            img.close()
            return
        }
        val input = InputImage.fromMediaImage(media, img.imageInfo.rotationDegrees)
        faces.process(input)
            .addOnSuccessListener { list -> publish(m, list.size, now) }
            .addOnFailureListener { publish(m, 0, now) }
            .addOnCompleteListener { img.close() }
    }

    private fun publish(m: Float, faceCount: Int, t0: Long) {
        if (!running) return
        counts.addLast(faceCount)
        while (counts.size > COUNT_WINDOW) counts.removeFirst()
        val people = counts.max()
        beacon.update(room, m, people, true)
        val ms = SystemClock.elapsedRealtime() - t0
        status.text = "Phòng %d · chuyển động %.2f · %d người · xử lý %d ms\n%s".format(room, m, people, ms, bleState)
    }

    override fun onDestroy() {
        if (running) stop()
        faces.close()
        analysisExecutor.shutdown()
        super.onDestroy()
    }
}
