package com.byebyedima.mobile.ui.screens

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.provider.Settings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.FileProvider
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.byebyedima.mobile.BuildConfig
import com.byebyedima.mobile.R
import com.byebyedima.mobile.domain.ConnectionStatus
import com.byebyedima.mobile.domain.ConnectionUiState
import com.byebyedima.mobile.ui.AppViewModel
import com.byebyedima.mobile.ui.MobileUpdateUiState
import com.byebyedima.mobile.ui.PcUpdateUiState
import com.byebyedima.mobile.ui.components.AmbientBackground
import com.byebyedima.mobile.ui.components.GhostButton
import com.byebyedima.mobile.ui.components.GlassSurface
import com.byebyedima.mobile.ui.components.GradientButton
import com.byebyedima.mobile.ui.components.InlineError
import com.byebyedima.mobile.ui.components.ScreenHeader
import com.byebyedima.mobile.ui.theme.BbdColors
import com.byebyedima.mobile.ui.theme.BbdTypography
import java.io.File
import java.util.Locale
import kotlinx.coroutines.flow.collectLatest

@Composable
fun UpdateScreen(
    vm: AppViewModel,
    connState: ConnectionUiState,
    onBack: () -> Unit,
    onOpenConnect: () -> Unit,
    onMessage: (String) -> Unit,
) {
    val mobileState by vm.mobileUpdate.collectAsStateWithLifecycle()
    val pcState by vm.pcUpdate.collectAsStateWithLifecycle()
    val context = LocalContext.current
    var pendingPermissionPath by remember { mutableStateOf<String?>(null) }

    val installerLauncher = rememberLauncherForActivityResult(ActivityResultContracts.StartActivityForResult()) { }
    val settingsLauncher = rememberLauncherForActivityResult(ActivityResultContracts.StartActivityForResult()) {
        val path = pendingPermissionPath
        pendingPermissionPath = null
        if (path != null) {
            if (context.packageManager.canRequestPackageInstalls()) {
                vm.markInstallerLaunched()
                launchApkInstaller(context, path, onMessage) { intent -> installerLauncher.launch(intent) }
            } else {
                onMessage("Разрешение на установку не выдано")
            }
        }
    }

    val installApk: (String) -> Unit = remember(context) {
        { path ->
            val file = File(path)
            if (!file.exists()) {
                onMessage("Файл обновления не найден — скачайте его заново")
            } else if (!context.packageManager.canRequestPackageInstalls()) {
                pendingPermissionPath = path
                val opened = runCatching {
                    settingsLauncher.launch(Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:${context.packageName}")))
                }.isSuccess
                if (!opened) onMessage("Разрешите установку из неизвестных источников в настройках Android")
            } else {
                vm.markInstallerLaunched()
                launchApkInstaller(context, path, onMessage) { intent -> installerLauncher.launch(intent) }
            }
        }
    }

    val latestInstall by rememberUpdatedState(installApk)
    LaunchedEffect(Unit) {
        vm.installRequests.collectLatest { path -> latestInstall(path) }
    }

    LaunchedEffect(Unit) {
        vm.checkMobileUpdate()
        if (vm.pcUpdate.value !is PcUpdateUiState.Applying && vm.pcUpdate.value !is PcUpdateUiState.Reconnecting) {
            vm.checkPcUpdate()
        }
    }

    AmbientBackground(
        modifier = Modifier.fillMaxSize(),
        accentA = Color(0xFF10B981),
        accentB = Color(0xFF0EA5E9),
        accentC = Color(0xFFA3E635),
    ) {
        Column(modifier = Modifier.fillMaxSize().statusBarsPadding().navigationBarsPadding()) {
            Spacer(Modifier.height(8.dp))
            ScreenHeader(title = "Обновления", onBack = onBack)
            Column(
                modifier = Modifier
                    .weight(1f)
                    .fillMaxWidth()
                    .verticalScroll(rememberScrollState())
                    .padding(horizontal = 20.dp),
            ) {
                Spacer(Modifier.height(14.dp))
                MobileUpdateCard(
                    state = mobileState,
                    onCheck = { vm.checkMobileUpdate() },
                    onDownload = { vm.downloadMobileUpdate() },
                    onCancelDownload = { vm.cancelMobileDownload() },
                    onInstall = { installApk(vm.mobileUpdate.value.let { if (it is MobileUpdateUiState.ReadyToInstall) it.apkPath else "" }) },
                )
                Spacer(Modifier.height(14.dp))
                PcUpdateCard(
                    state = pcState,
                    connState = connState,
                    onCheck = { vm.checkPcUpdate() },
                    onApply = { vm.applyPcUpdate() },
                    onOpenConnect = onOpenConnect,
                    onReconnect = { vm.retryConnection() },
                )
                Spacer(Modifier.height(16.dp))
                Row(
                    modifier = Modifier.fillMaxWidth().padding(bottom = 18.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.Center,
                ) {
                    Icon(painterResource(R.drawable.ic_shield), contentDescription = null, tint = BbdColors.TextTertiary, modifier = Modifier.size(14.dp))
                    Spacer(Modifier.width(6.dp))
                    Text(
                        "Обновления принимаются только из GitHub Releases и проверяются подписью",
                        style = BbdTypography.labelMedium.copy(fontSize = 11.5.sp),
                        color = BbdColors.TextTertiary,
                        textAlign = TextAlign.Center,
                    )
                }
            }
        }
    }
}

private fun launchApkInstaller(context: Context, path: String, onMessage: (String) -> Unit, launch: (Intent) -> Unit) {
    runCatching {
        val file = File(path)
        val uri = FileProvider.getUriForFile(context, "${context.packageName}.fileprovider", file)
        val intent = Intent(Intent.ACTION_VIEW)
            .setDataAndType(uri, "application/vnd.android.package-archive")
            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
        launch(intent)
    }.onFailure {
        onMessage("Не удалось открыть системный установщик Android")
    }
}

@Composable
private fun UpdateCardHeader(
    iconRes: Int,
    gradient: List<Color>,
    title: String,
    subtitle: String,
    pillText: String?,
    pillColor: Color,
) {
    Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
        Box(
            modifier = Modifier.size(46.dp).clip(RoundedCornerShape(15.dp)).background(Brush.linearGradient(gradient)),
            contentAlignment = Alignment.Center,
        ) {
            Icon(painterResource(iconRes), contentDescription = null, tint = Color(0xFF07070E), modifier = Modifier.size(24.dp))
        }
        Spacer(Modifier.width(12.dp))
        Column(modifier = Modifier.weight(1f)) {
            Text(title, style = BbdTypography.titleMedium.copy(fontSize = 16.5.sp), color = BbdColors.TextPrimary, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Spacer(Modifier.height(2.dp))
            Text(subtitle, style = BbdTypography.labelMedium.copy(fontSize = 11.5.sp), color = BbdColors.TextSecondary, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
        if (pillText != null) {
            Spacer(Modifier.width(6.dp))
            Box(
                modifier = Modifier
                    .clip(RoundedCornerShape(50))
                    .background(pillColor.copy(alpha = 0.14f))
                    .border(1.dp, pillColor.copy(alpha = 0.35f), RoundedCornerShape(50))
                    .padding(horizontal = 8.dp, vertical = 4.dp),
            ) {
                Text(pillText, style = BbdTypography.labelMedium.copy(fontSize = 11.sp, fontWeight = FontWeight.SemiBold), color = pillColor, maxLines = 1)
            }
        }
    }
}

@Composable
private fun GradientProgress(progress: Float, gradient: List<Color>, modifier: Modifier = Modifier) {
    val animated by animateFloatAsState(progress.coerceIn(0f, 1f), animationSpec = tween(350), label = "update-progress")
    Box(modifier = modifier.fillMaxWidth().height(8.dp).clip(RoundedCornerShape(50)).background(Color(0x1FFFFFFF))) {
        Box(
            modifier = Modifier
                .fillMaxHeight()
                .fillMaxWidth(animated.coerceAtLeast(0.02f))
                .clip(RoundedCornerShape(50))
                .background(Brush.horizontalGradient(gradient)),
        )
    }
}

@Composable
private fun NotesText(notes: String?, modifier: Modifier = Modifier) {
    if (!notes.isNullOrBlank()) {
        Text(
            text = notes,
            modifier = modifier.fillMaxWidth().clip(RoundedCornerShape(14.dp)).background(Color(0x0DFFFFFF)).padding(12.dp),
            style = BbdTypography.bodySmall.copy(lineHeight = 17.sp),
            color = BbdColors.TextSecondary,
            maxLines = 6,
            overflow = TextOverflow.Ellipsis,
        )
    }
}

private fun formatSize(bytes: Long): String = String.format(Locale.US, "%.1f МБ", bytes / 1024.0 / 1024.0)

@Composable
private fun MobileUpdateCard(
    state: MobileUpdateUiState,
    onCheck: () -> Unit,
    onDownload: () -> Unit,
    onCancelDownload: () -> Unit,
    onInstall: () -> Unit,
) {
    val (pillText, pillColor) = when (state) {
        MobileUpdateUiState.Idle -> null to BbdColors.TextSecondary
        MobileUpdateUiState.Checking -> "Проверка" to BbdColors.Ice
        is MobileUpdateUiState.UpToDate -> "Актуально" to BbdColors.Success
        is MobileUpdateUiState.Available -> "Есть обновление" to Color(0xFFBEF264)
        is MobileUpdateUiState.Downloading -> "Загрузка ${state.progress}%" to BbdColors.Ice
        is MobileUpdateUiState.ReadyToInstall -> "Проверено" to BbdColors.Success
        is MobileUpdateUiState.Error -> "Ошибка" to BbdColors.Danger
    }
    GlassSurface(modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(28.dp)) {
        Column(modifier = Modifier.padding(18.dp)) {
            UpdateCardHeader(
                iconRes = R.drawable.ic_phone,
                gradient = BbdColors.GradUpdate,
                title = "Этот телефон",
                subtitle = "ByeByeDima · v${BuildConfig.VERSION_NAME}",
                pillText = pillText,
                pillColor = pillColor,
            )
            Spacer(Modifier.height(16.dp))
            when (state) {
                MobileUpdateUiState.Idle -> {
                    GradientButton(
                        text = "Проверить обновления",
                        onClick = onCheck,
                        gradient = BbdColors.GradUpdate,
                        modifier = Modifier.fillMaxWidth(),
                        icon = R.drawable.ic_refresh,
                    )
                }
                MobileUpdateUiState.Checking -> {
                    Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(vertical = 6.dp)) {
                        androidx.compose.material3.CircularProgressIndicator(color = Color(0xFFBEF264), strokeWidth = 2.5.dp, modifier = Modifier.size(18.dp))
                        Spacer(Modifier.width(10.dp))
                        Text("Проверяем GitHub Releases…", style = BbdTypography.bodyMedium, color = BbdColors.TextSecondary)
                    }
                }
                is MobileUpdateUiState.UpToDate -> {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Icon(painterResource(R.drawable.ic_check), contentDescription = null, tint = BbdColors.Success, modifier = Modifier.size(18.dp))
                        Spacer(Modifier.width(8.dp))
                        Text("Установлена последняя версия", style = BbdTypography.bodyMedium, color = BbdColors.TextPrimary)
                    }
                    if (state.latest != null) {
                        Spacer(Modifier.height(6.dp))
                        Text("Последний релиз: v${state.latest}", style = BbdTypography.labelMedium, color = BbdColors.TextSecondary)
                    }
                    Spacer(Modifier.height(14.dp))
                    GhostButton(text = "Проверить снова", onClick = onCheck, modifier = Modifier.fillMaxWidth(), icon = R.drawable.ic_refresh, height = 50.dp)
                }
                is MobileUpdateUiState.Available -> {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text("Доступна версия", style = BbdTypography.bodyMedium, color = BbdColors.TextSecondary)
                        Spacer(Modifier.width(6.dp))
                        Text("v${state.info.version}", style = BbdTypography.titleMedium, color = Color(0xFFBEF264))
                        Spacer(Modifier.weight(1f))
                        Text(formatSize(state.info.size), style = BbdTypography.labelMedium, color = BbdColors.TextSecondary)
                    }
                    NotesText(state.info.notes, modifier = Modifier.padding(top = 12.dp))
                    Spacer(Modifier.height(14.dp))
                    GradientButton(
                        text = "Доступно обновление · v${state.info.version}",
                        onClick = onDownload,
                        gradient = BbdColors.GradUpdate,
                        modifier = Modifier.fillMaxWidth(),
                        icon = R.drawable.ic_download,
                    )
                    Spacer(Modifier.height(8.dp))
                    Text(
                        "Скачаем APK, проверим SHA-256 и электронную подпись и откроем системный установщик.",
                        style = BbdTypography.labelMedium.copy(lineHeight = 16.sp),
                        color = BbdColors.TextTertiary,
                    )
                }
                is MobileUpdateUiState.Downloading -> {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text("Загрузка v${state.info.version}", style = BbdTypography.bodyMedium, color = BbdColors.TextPrimary)
                        Spacer(Modifier.weight(1f))
                        Text("${state.progress}%", style = BbdTypography.titleMedium, color = Color(0xFFBEF264))
                    }
                    Spacer(Modifier.height(10.dp))
                    GradientProgress(progress = state.progress / 100f, gradient = BbdColors.GradUpdate)
                    Spacer(Modifier.height(8.dp))
                    Text("${formatSize(state.info.size)} · после загрузки проверим целостность", style = BbdTypography.labelMedium, color = BbdColors.TextSecondary)
                    Spacer(Modifier.height(12.dp))
                    GhostButton(text = "Отменить загрузку", onClick = onCancelDownload, modifier = Modifier.fillMaxWidth(), height = 48.dp)
                }
                is MobileUpdateUiState.ReadyToInstall -> {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Icon(painterResource(R.drawable.ic_check), contentDescription = null, tint = BbdColors.Success, modifier = Modifier.size(18.dp))
                        Spacer(Modifier.width(8.dp))
                        Text("Файл v${state.info.version} загружен и проверен", style = BbdTypography.bodyMedium, color = BbdColors.TextPrimary)
                    }
                    Spacer(Modifier.height(14.dp))
                    GradientButton(
                        text = if (state.installerLaunched) "Открыть установщик ещё раз" else "Установить обновление",
                        onClick = onInstall,
                        gradient = BbdColors.GradUpdate,
                        modifier = Modifier.fillMaxWidth(),
                        icon = R.drawable.ic_download,
                    )
                    Spacer(Modifier.height(8.dp))
                    Text(
                        if (state.installerLaunched) "Подтвердите установку в системном окне Android. После обновления приложение откроется с сохранёнными настройками."
                        else "Откроется системный установщик Android. Понадобится разрешить установку из этого приложения.",
                        style = BbdTypography.labelMedium.copy(lineHeight = 16.sp),
                        color = BbdColors.TextTertiary,
                    )
                }
                is MobileUpdateUiState.Error -> {
                    InlineError(state.message)
                    Spacer(Modifier.height(12.dp))
                    GhostButton(text = "Проверить снова", onClick = onCheck, modifier = Modifier.fillMaxWidth(), icon = R.drawable.ic_refresh, height = 50.dp)
                }
            }
        }
    }
}

@Composable
private fun PcUpdateCard(
    state: PcUpdateUiState,
    connState: ConnectionUiState,
    onCheck: () -> Unit,
    onApply: () -> Unit,
    onOpenConnect: () -> Unit,
    onReconnect: () -> Unit,
) {
    val connected = connState.status == ConnectionStatus.CONNECTED
    val busy = state is PcUpdateUiState.Applying || state is PcUpdateUiState.Reconnecting
    val (pillText, pillColor) = when (state) {
        PcUpdateUiState.Idle -> (if (connected) "Проверка" else "Нет связи") to (if (connected) BbdColors.Ice else BbdColors.Warning)
        PcUpdateUiState.Checking -> "Проверка" to BbdColors.Ice
        is PcUpdateUiState.UpToDate -> "Актуально" to BbdColors.Success
        is PcUpdateUiState.Available -> "Есть обновление" to Color(0xFFBEF264)
        is PcUpdateUiState.Applying -> "Обновление…" to BbdColors.Ice
        is PcUpdateUiState.Reconnecting -> "Перезапуск…" to BbdColors.Ice
        is PcUpdateUiState.Done -> "Обновлено" to BbdColors.Success
        is PcUpdateUiState.Error -> "Ошибка" to BbdColors.Danger
    }
    GlassSurface(modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(28.dp)) {
        Column(modifier = Modifier.padding(18.dp)) {
            UpdateCardHeader(
                iconRes = R.drawable.ic_desktop,
                gradient = BbdColors.GradFreeze,
                title = "Компьютер",
                subtitle = when {
                    connState.pcName != null && connState.pcVersion != null -> "${connState.pcName} · v${connState.pcVersion}"
                    connState.pcName != null -> connState.pcName
                    else -> "System32_cmd"
                },
                pillText = pillText,
                pillColor = pillColor,
            )
            Spacer(Modifier.height(16.dp))
            when {
                !connected && state !is PcUpdateUiState.Applying && state !is PcUpdateUiState.Reconnecting -> {
                    Text(
                        text = when {
                            connState.authLost -> "Сопряжение с компьютером устарело. Подтвердите подключение заново."
                            connState.status == ConnectionStatus.CONNECTING -> "Подключаемся к компьютеру…"
                            connState.status == ConnectionStatus.NOT_CONFIGURED -> "Компьютер не подключён."
                            else -> "Нет связи с компьютером. Обновление можно запустить, когда он появится в сети."
                        },
                        style = BbdTypography.bodyMedium,
                        color = BbdColors.TextSecondary,
                    )
                    Spacer(Modifier.height(12.dp))
                    if (connState.status == ConnectionStatus.NOT_CONFIGURED || connState.authLost) {
                        GradientButton(
                            text = "Подключить компьютер",
                            onClick = onOpenConnect,
                            gradient = BbdColors.GradFreeze,
                            modifier = Modifier.fillMaxWidth(),
                            icon = R.drawable.ic_wifi,
                        )
                    } else {
                        GhostButton(
                            text = "Повторить подключение",
                            onClick = onReconnect,
                            modifier = Modifier.fillMaxWidth(),
                            icon = R.drawable.ic_refresh,
                            height = 50.dp,
                        )
                    }
                }
                else -> when (state) {
                    PcUpdateUiState.Idle -> {
                        GhostButton(text = "Проверить обновления компьютера", onClick = onCheck, modifier = Modifier.fillMaxWidth(), icon = R.drawable.ic_refresh, height = 50.dp)
                    }
                    PcUpdateUiState.Checking -> {
                        Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(vertical = 6.dp)) {
                            androidx.compose.material3.CircularProgressIndicator(color = Color(0xFF67E8F9), strokeWidth = 2.5.dp, modifier = Modifier.size(18.dp))
                            Spacer(Modifier.width(10.dp))
                            Text("Компьютер проверяет GitHub Releases…", style = BbdTypography.bodyMedium, color = BbdColors.TextSecondary)
                        }
                    }
                    is PcUpdateUiState.UpToDate -> {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Icon(painterResource(R.drawable.ic_check), contentDescription = null, tint = BbdColors.Success, modifier = Modifier.size(18.dp))
                            Spacer(Modifier.width(8.dp))
                            Text("На компьютере последняя версия", style = BbdTypography.bodyMedium, color = BbdColors.TextPrimary)
                        }
                        Spacer(Modifier.height(6.dp))
                        Text("Установлено: v${state.current}", style = BbdTypography.labelMedium, color = BbdColors.TextSecondary)
                        Spacer(Modifier.height(14.dp))
                        GhostButton(text = "Проверить снова", onClick = onCheck, modifier = Modifier.fillMaxWidth(), icon = R.drawable.ic_refresh, height = 50.dp)
                    }
                    is PcUpdateUiState.Available -> {
                        val newVersion = state.check.latestVersion ?: "?"
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Text("Доступна версия", style = BbdTypography.bodyMedium, color = BbdColors.TextSecondary)
                            Spacer(Modifier.width(6.dp))
                            Text("v$newVersion", style = BbdTypography.titleMedium, color = Color(0xFFBEF264))
                            Spacer(Modifier.weight(1f))
                            state.check.size?.let { Text(formatSize(it), style = BbdTypography.labelMedium, color = BbdColors.TextSecondary) }
                        }
                        NotesText(state.check.notes, modifier = Modifier.padding(top = 12.dp))
                        Spacer(Modifier.height(14.dp))
                        GradientButton(
                            text = "Доступно обновление · v$newVersion",
                            onClick = onApply,
                            gradient = BbdColors.GradUpdate,
                            modifier = Modifier.fillMaxWidth(),
                            icon = R.drawable.ic_download,
                        )
                        Spacer(Modifier.height(8.dp))
                        Text(
                            "Компьютер скачает обновление, проверит SHA-256 и подпись, установит его и перезапустится. Сопряжение и настройки сохранятся.",
                            style = BbdTypography.labelMedium.copy(lineHeight = 16.sp),
                            color = BbdColors.TextTertiary,
                        )
                    }
                    is PcUpdateUiState.Applying -> {
                        val phaseLabel = when (state.phase) {
                            "downloading" -> "Компьютер загружает обновление…"
                            "verifying" -> "Проверка целостности и подписи…"
                            "installing" -> "Установка и перезапуск…"
                            else -> "Подготовка обновления…"
                        }
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Text(phaseLabel, style = BbdTypography.bodyMedium, color = BbdColors.TextPrimary, modifier = Modifier.weight(1f))
                            Text("${state.progress.coerceIn(0, 100)}%", style = BbdTypography.titleMedium, color = Color(0xFFBEF264))
                        }
                        Spacer(Modifier.height(10.dp))
                        GradientProgress(progress = state.progress / 100f, gradient = BbdColors.GradUpdate)
                        Spacer(Modifier.height(8.dp))
                        Text("v${state.check.latestVersion} · не выключайте компьютер", style = BbdTypography.labelMedium, color = BbdColors.TextSecondary)
                    }
                    is PcUpdateUiState.Reconnecting -> {
                        PulsingDots()
                        Spacer(Modifier.height(8.dp))
                        Text("Компьютер перезапускается…", style = BbdTypography.bodyMedium, color = BbdColors.TextPrimary)
                        Spacer(Modifier.height(4.dp))
                        Text("Ожидаем подключение к v${state.targetVersion}. Обычно это занимает несколько секунд.", style = BbdTypography.labelMedium.copy(lineHeight = 16.sp), color = BbdColors.TextSecondary)
                    }
                    is PcUpdateUiState.Done -> {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Icon(painterResource(R.drawable.ic_check), contentDescription = null, tint = BbdColors.Success, modifier = Modifier.size(18.dp))
                            Spacer(Modifier.width(8.dp))
                            Text("Компьютер обновлён до v${state.version}", style = BbdTypography.bodyMedium, color = BbdColors.TextPrimary)
                        }
                        Spacer(Modifier.height(14.dp))
                        GhostButton(text = "Проверить снова", onClick = onCheck, modifier = Modifier.fillMaxWidth(), icon = R.drawable.ic_refresh, height = 50.dp)
                    }
                    is PcUpdateUiState.Error -> {
                        InlineError(state.message)
                        Spacer(Modifier.height(12.dp))
                        GhostButton(text = "Проверить снова", onClick = onCheck, modifier = Modifier.fillMaxWidth(), icon = R.drawable.ic_refresh, height = 50.dp)
                    }
                }
            }
        }
    }
}

@Composable
private fun PulsingDots() {
    val transition = rememberInfiniteTransition(label = "dots")
    val phase by transition.animateFloat(
        initialValue = 0f,
        targetValue = 1f,
        animationSpec = infiniteRepeatable(tween(1200, easing = FastOutSlowInEasing), RepeatMode.Restart),
        label = "dots-phase",
    )
    Row(verticalAlignment = Alignment.CenterVertically) {
        for (i in 0 until 3) {
            val local = ((phase * 3f) - i).coerceIn(0f, 1f)
            val alpha = 0.3f + 0.7f * (1f - kotlin.math.abs(local - 0.5f) * 2f)
            Box(
                modifier = Modifier
                    .padding(end = 6.dp)
                    .size(8.dp)
                    .clip(RoundedCornerShape(50))
                    .background(Color(0xFF67E8F9).copy(alpha = alpha)),
            )
        }
    }
}
