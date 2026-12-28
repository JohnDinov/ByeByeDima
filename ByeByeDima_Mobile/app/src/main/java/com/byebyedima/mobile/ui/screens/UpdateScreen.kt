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
import androidx.compose.material3.CircularProgressIndicator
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
import com.byebyedima.mobile.ui.components.AccentIconTile
import com.byebyedima.mobile.ui.components.BbdProgress
import com.byebyedima.mobile.ui.components.GhostButton
import com.byebyedima.mobile.ui.components.GradientButton
import com.byebyedima.mobile.ui.components.InlineError
import com.byebyedima.mobile.ui.components.NightBackground
import com.byebyedima.mobile.ui.components.NightPanel
import com.byebyedima.mobile.ui.components.NightTag
import com.byebyedima.mobile.ui.components.Reveal
import com.byebyedima.mobile.ui.components.ScreenHeader
import com.byebyedima.mobile.ui.theme.BbdColors
import com.byebyedima.mobile.ui.theme.BbdMono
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
                onMessage("Установка не разрешена")
            }
        }
    }

    val installApk: (String) -> Unit = remember(context) {
        { path ->
            val file = File(path)
            if (!file.exists()) {
                onMessage("Файл обновления не найден")
            } else if (!context.packageManager.canRequestPackageInstalls()) {
                pendingPermissionPath = path
                val opened = runCatching {
                    settingsLauncher.launch(Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:${context.packageName}")))
                }.isSuccess
                if (!opened) onMessage("Разрешите установку в настройках Android")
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

    NightBackground(modifier = Modifier.fillMaxSize(), accent = BbdColors.Mint, showMoon = false) {
        Column(modifier = Modifier.fillMaxSize().statusBarsPadding().navigationBarsPadding()) {
            Spacer(Modifier.height(4.dp))
            ScreenHeader(title = "Обновления", onBack = onBack)
            Column(
                modifier = Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()).padding(horizontal = 18.dp),
            ) {
                Spacer(Modifier.height(10.dp))
                Reveal(index = 0) {
                    MobileUpdateCard(
                        state = mobileState,
                        onCheck = { vm.checkMobileUpdate() },
                        onDownload = { vm.downloadMobileUpdate() },
                        onCancelDownload = { vm.cancelMobileDownload() },
                        onInstall = { installApk(vm.mobileUpdate.value.let { if (it is MobileUpdateUiState.ReadyToInstall) it.apkPath else "" }) },
                    )
                }
                Spacer(Modifier.height(12.dp))
                Reveal(index = 1) {
                    PcUpdateCard(
                        state = pcState,
                        connState = connState,
                        onCheck = { vm.checkPcUpdate() },
                        onApply = { vm.applyPcUpdate() },
                        onOpenConnect = onOpenConnect,
                        onReconnect = { vm.retryConnection() },
                    )
                }
                Spacer(Modifier.height(14.dp))
                Row(
                    modifier = Modifier.fillMaxWidth().padding(bottom = 18.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.Center,
                ) {
                    Icon(painterResource(R.drawable.ic_shield), contentDescription = null, tint = BbdColors.Dim, modifier = Modifier.size(13.dp))
                    Spacer(Modifier.width(6.dp))
                    Text(
                        "GitHub Releases · подпись и SHA-256",
                        style = BbdTypography.labelSmall,
                        color = BbdColors.Dim,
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
        onMessage("Не удалось открыть установщик")
    }
}

@Composable
private fun UpdateCardHeader(
    iconRes: Int,
    accent: Color,
    title: String,
    subtitle: String,
    tagText: String?,
    tagColor: Color,
) {
    Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
        AccentIconTile(icon = iconRes, accent = accent, size = 42.dp, iconSize = 21.dp)
        Spacer(Modifier.width(11.dp))
        Column(modifier = Modifier.weight(1f)) {
            Text(title, style = BbdTypography.titleMedium.copy(fontWeight = FontWeight.Bold), color = BbdColors.Ivory, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Spacer(Modifier.height(1.dp))
            Text(subtitle, style = BbdTypography.labelSmall.copy(fontFamily = BbdMono), color = BbdColors.Muted, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
        if (tagText != null) {
            Spacer(Modifier.width(6.dp))
            NightTag(tagText, tagColor)
        }
    }
}

@Composable
private fun NotesText(notes: String?, modifier: Modifier = Modifier) {
    if (!notes.isNullOrBlank()) {
        Text(
            text = notes,
            modifier = modifier
                .fillMaxWidth()
                .clip(RoundedCornerShape(13.dp))
                .background(Color(0xFF0B1421).copy(alpha = 0.7f))
                .border(1.dp, BbdColors.Line.copy(alpha = 0.7f), RoundedCornerShape(13.dp))
                .padding(11.dp),
            style = BbdTypography.bodySmall.copy(lineHeight = 17.sp),
            color = BbdColors.Muted,
            maxLines = 6,
            overflow = TextOverflow.Ellipsis,
        )
    }
}

private fun formatSize(bytes: Long): String = String.format(Locale.US, "%.1f МБ", bytes / 1024.0 / 1024.0)

@Composable
private fun CheckLine(text: String, color: Color = BbdColors.Mint, mono: Boolean = false) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Icon(painterResource(R.drawable.ic_check), contentDescription = null, tint = color, modifier = Modifier.size(17.dp))
        Spacer(Modifier.width(7.dp))
        Text(
            text,
            style = BbdTypography.bodyMedium.copy(
                fontWeight = FontWeight.Medium,
                fontFamily = if (mono) BbdMono else com.byebyedima.mobile.ui.theme.Manrope,
            ),
            color = BbdColors.Ivory,
        )
    }
}

@Composable
private fun CheckingLine(text: String, color: Color) {
    Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(vertical = 4.dp)) {
        CircularProgressIndicator(color = color, strokeWidth = 2.2.dp, modifier = Modifier.size(17.dp))
        Spacer(Modifier.width(9.dp))
        Text(text, style = BbdTypography.bodyMedium, color = BbdColors.Muted)
    }
}

@Composable
private fun MobileUpdateCard(
    state: MobileUpdateUiState,
    onCheck: () -> Unit,
    onDownload: () -> Unit,
    onCancelDownload: () -> Unit,
    onInstall: () -> Unit,
) {
    val (tagText, tagColor) = when (state) {
        MobileUpdateUiState.Idle -> null to BbdColors.Muted
        MobileUpdateUiState.Checking -> "проверка" to BbdColors.Sky
        is MobileUpdateUiState.UpToDate -> "актуально" to BbdColors.Mint
        is MobileUpdateUiState.Available -> "есть обновление" to BbdColors.Mint
        is MobileUpdateUiState.Downloading -> "${state.progress}%" to BbdColors.Sky
        is MobileUpdateUiState.ReadyToInstall -> "проверено" to BbdColors.Mint
        is MobileUpdateUiState.Error -> "ошибка" to BbdColors.Coral
    }
    NightPanel(modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(26.dp), accent = BbdColors.Mint) {
        Column(modifier = Modifier.padding(15.dp)) {
            UpdateCardHeader(
                iconRes = R.drawable.ic_phone,
                accent = BbdColors.Mint,
                title = "Телефон",
                subtitle = "v${BuildConfig.VERSION_NAME}",
                tagText = tagText,
                tagColor = tagColor,
            )
            Spacer(Modifier.height(13.dp))
            when (state) {
                MobileUpdateUiState.Idle -> {
                    GradientButton(
                        text = "Проверить обновления",
                        onClick = onCheck,
                        gradient = BbdColors.GradUpdate,
                        modifier = Modifier.fillMaxWidth(),
                        icon = R.drawable.ic_refresh,
                        height = 52.dp,
                    )
                }
                MobileUpdateUiState.Checking -> CheckingLine("Проверяем GitHub Releases…", BbdColors.Mint)
                is MobileUpdateUiState.UpToDate -> {
                    CheckLine("v${state.current} · актуально", mono = true)
                    Spacer(Modifier.height(12.dp))
                    GhostButton(text = "Проверить снова", onClick = onCheck, modifier = Modifier.fillMaxWidth(), icon = R.drawable.ic_refresh, height = 48.dp)
                }
                is MobileUpdateUiState.Available -> {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text("v${state.info.version}", style = BbdTypography.titleLarge.copy(fontFamily = BbdMono), color = BbdColors.Mint)
                        Spacer(Modifier.weight(1f))
                        Text(formatSize(state.info.size), style = BbdTypography.labelMedium.copy(fontFamily = BbdMono), color = BbdColors.Muted)
                    }
                    NotesText(state.info.notes, modifier = Modifier.padding(top = 9.dp))
                    Spacer(Modifier.height(12.dp))
                    GradientButton(
                        text = "Скачать v${state.info.version}",
                        onClick = onDownload,
                        gradient = BbdColors.GradUpdate,
                        modifier = Modifier.fillMaxWidth(),
                        icon = R.drawable.ic_download,
                        height = 52.dp,
                    )
                }
                is MobileUpdateUiState.Downloading -> {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text("Загрузка v${state.info.version}", style = BbdTypography.bodyMedium, color = BbdColors.Ivory)
                        Spacer(Modifier.weight(1f))
                        Text("${state.progress}%", style = BbdTypography.titleMedium.copy(fontFamily = BbdMono), color = BbdColors.Mint)
                    }
                    Spacer(Modifier.height(8.dp))
                    BbdProgress(progress = state.progress / 100f, color = BbdColors.Mint)
                    Spacer(Modifier.height(7.dp))
                    Text(formatSize(state.info.size), style = BbdTypography.labelSmall.copy(fontFamily = BbdMono), color = BbdColors.Muted)
                    Spacer(Modifier.height(10.dp))
                    GhostButton(text = "Отменить", onClick = onCancelDownload, modifier = Modifier.fillMaxWidth(), height = 46.dp)
                }
                is MobileUpdateUiState.ReadyToInstall -> {
                    CheckLine("v${state.info.version} проверен", mono = true)
                    Spacer(Modifier.height(12.dp))
                    GradientButton(
                        text = if (state.installerLaunched) "Открыть установщик ещё раз" else "Установить",
                        onClick = onInstall,
                        gradient = BbdColors.GradUpdate,
                        modifier = Modifier.fillMaxWidth(),
                        icon = R.drawable.ic_download,
                        height = 52.dp,
                    )
                    Spacer(Modifier.height(7.dp))
                    Text(
                        if (state.installerLaunched) "Подтвердите установку в окне Android."
                        else "Откроется системный установщик Android.",
                        style = BbdTypography.labelSmall,
                        color = BbdColors.Dim,
                    )
                }
                is MobileUpdateUiState.Error -> {
                    InlineError(state.message)
                    Spacer(Modifier.height(10.dp))
                    GhostButton(text = "Проверить снова", onClick = onCheck, modifier = Modifier.fillMaxWidth(), icon = R.drawable.ic_refresh, height = 48.dp)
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
    val (tagText, tagColor) = when (state) {
        PcUpdateUiState.Idle -> (if (connected) "проверка" else "нет связи") to (if (connected) BbdColors.Sky else BbdColors.Amber)
        PcUpdateUiState.Checking -> "проверка" to BbdColors.Sky
        is PcUpdateUiState.UpToDate -> "актуально" to BbdColors.Mint
        is PcUpdateUiState.Available -> "есть обновление" to BbdColors.Mint
        is PcUpdateUiState.Applying -> "${state.progress}%" to BbdColors.Sky
        is PcUpdateUiState.Reconnecting -> "перезапуск" to BbdColors.Sky
        is PcUpdateUiState.Done -> "обновлено" to BbdColors.Mint
        is PcUpdateUiState.Error -> "ошибка" to BbdColors.Coral
    }
    NightPanel(modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(26.dp), accent = BbdColors.Sky) {
        Column(modifier = Modifier.padding(15.dp)) {
            UpdateCardHeader(
                iconRes = R.drawable.ic_desktop,
                accent = BbdColors.Sky,
                title = "Компьютер",
                subtitle = when {
                    connState.pcName != null && connState.pcVersion != null -> "${connState.pcName} · v${connState.pcVersion}"
                    connState.pcName != null -> connState.pcName
                    else -> "System32_cmd"
                },
                tagText = tagText,
                tagColor = tagColor,
            )
            Spacer(Modifier.height(13.dp))
            when {
                !connected && state !is PcUpdateUiState.Applying && state !is PcUpdateUiState.Reconnecting -> {
                    Text(
                        text = when {
                            connState.authLost -> "Связь устарела — подключите ПК заново."
                            connState.status == ConnectionStatus.CONNECTING -> "Подключение…"
                            connState.status == ConnectionStatus.NOT_CONFIGURED -> "ПК не подключён."
                            else -> "ПК недоступен."
                        },
                        style = BbdTypography.bodyMedium,
                        color = BbdColors.Muted,
                    )
                    Spacer(Modifier.height(10.dp))
                    if (connState.status == ConnectionStatus.NOT_CONFIGURED || connState.authLost) {
                        GradientButton(
                            text = "Подключить компьютер",
                            onClick = onOpenConnect,
                            gradient = BbdColors.GradFreeze,
                            modifier = Modifier.fillMaxWidth(),
                            icon = R.drawable.ic_wifi,
                            height = 52.dp,
                        )
                    } else {
                        GhostButton(text = "Повторить подключение", onClick = onReconnect, modifier = Modifier.fillMaxWidth(), icon = R.drawable.ic_refresh, height = 48.dp)
                    }
                }
                else -> when (state) {
                    PcUpdateUiState.Idle -> {
                        GhostButton(text = "Проверить обновления ПК", onClick = onCheck, modifier = Modifier.fillMaxWidth(), icon = R.drawable.ic_refresh, height = 48.dp)
                    }
                    PcUpdateUiState.Checking -> CheckingLine("ПК проверяет GitHub Releases…", BbdColors.Sky)
                    is PcUpdateUiState.UpToDate -> {
                        CheckLine("v${state.current} · актуально", mono = true)
                        Spacer(Modifier.height(12.dp))
                        GhostButton(text = "Проверить снова", onClick = onCheck, modifier = Modifier.fillMaxWidth(), icon = R.drawable.ic_refresh, height = 48.dp)
                    }
                    is PcUpdateUiState.Available -> {
                        val newVersion = state.check.latestVersion ?: "?"
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Text("v$newVersion", style = BbdTypography.titleLarge.copy(fontFamily = BbdMono), color = BbdColors.Mint)
                            Spacer(Modifier.weight(1f))
                            state.check.size?.let { Text(formatSize(it), style = BbdTypography.labelMedium.copy(fontFamily = BbdMono), color = BbdColors.Muted) }
                        }
                        NotesText(state.check.notes, modifier = Modifier.padding(top = 9.dp))
                        Spacer(Modifier.height(12.dp))
                        GradientButton(
                            text = "Обновить ПК до v$newVersion",
                            onClick = onApply,
                            gradient = BbdColors.GradUpdate,
                            modifier = Modifier.fillMaxWidth(),
                            icon = R.drawable.ic_download,
                            height = 52.dp,
                        )
                        Spacer(Modifier.height(7.dp))
                        Text("ПК перезапустится · сопряжение сохранится", style = BbdTypography.labelSmall, color = BbdColors.Dim)
                    }
                    is PcUpdateUiState.Applying -> {
                        val phaseLabel = when (state.phase) {
                            "downloading" -> "ПК загружает…"
                            "verifying" -> "Проверка подписи…"
                            "installing" -> "Установка…"
                            else -> "Подготовка…"
                        }
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Text(phaseLabel, style = BbdTypography.bodyMedium.copy(fontWeight = FontWeight.Medium), color = BbdColors.Ivory, modifier = Modifier.weight(1f))
                            Text("${state.progress.coerceIn(0, 100)}%", style = BbdTypography.titleMedium.copy(fontFamily = BbdMono), color = BbdColors.Mint)
                        }
                        Spacer(Modifier.height(8.dp))
                        BbdProgress(progress = state.progress / 100f, color = BbdColors.Mint)
                        Spacer(Modifier.height(7.dp))
                        Text("v${state.check.latestVersion} · не выключайте ПК", style = BbdTypography.labelSmall.copy(fontFamily = BbdMono), color = BbdColors.Muted)
                    }
                    is PcUpdateUiState.Reconnecting -> {
                        PulsingDots()
                        Spacer(Modifier.height(8.dp))
                        Text("ПК перезапускается…", style = BbdTypography.bodyMedium.copy(fontWeight = FontWeight.Medium), color = BbdColors.Ivory)
                        Spacer(Modifier.height(2.dp))
                        Text("Ждём v${state.targetVersion}", style = BbdTypography.labelSmall.copy(fontFamily = BbdMono), color = BbdColors.Muted)
                    }
                    is PcUpdateUiState.Done -> {
                        CheckLine("ПК обновлён до v${state.version}", mono = true)
                        Spacer(Modifier.height(12.dp))
                        GhostButton(text = "Проверить снова", onClick = onCheck, modifier = Modifier.fillMaxWidth(), icon = R.drawable.ic_refresh, height = 48.dp)
                    }
                    is PcUpdateUiState.Error -> {
                        InlineError(state.message)
                        Spacer(Modifier.height(10.dp))
                        GhostButton(text = "Проверить снова", onClick = onCheck, modifier = Modifier.fillMaxWidth(), icon = R.drawable.ic_refresh, height = 48.dp)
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
            val alpha = 0.25f + 0.75f * (1f - kotlin.math.abs(local - 0.5f) * 2f)
            Box(
                modifier = Modifier
                    .padding(end = 6.dp)
                    .size(7.dp)
                    .clip(RoundedCornerShape(50))
                    .background(BbdColors.Sky.copy(alpha = alpha)),
            )
        }
    }
}
