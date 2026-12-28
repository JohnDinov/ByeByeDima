package com.byebyedima.mobile.ui.screens

import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.rotate
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.byebyedima.mobile.R
import com.byebyedima.mobile.core.DiscoveredPc
import com.byebyedima.mobile.domain.ConnectionStatus
import com.byebyedima.mobile.domain.ConnectionUiState
import com.byebyedima.mobile.ui.DiscoveryUiState
import com.byebyedima.mobile.ui.PairingUiState
import com.byebyedima.mobile.ui.components.AccentIconTile
import com.byebyedima.mobile.ui.components.GhostButton
import com.byebyedima.mobile.ui.components.GradientButton
import com.byebyedima.mobile.ui.components.IconCircleButton
import com.byebyedima.mobile.ui.components.InlineError
import com.byebyedima.mobile.ui.components.NightPanel
import com.byebyedima.mobile.ui.components.StatusDot
import com.byebyedima.mobile.ui.components.bbdFieldColors
import com.byebyedima.mobile.ui.components.bounceClick
import com.byebyedima.mobile.ui.theme.BbdColors
import com.byebyedima.mobile.ui.theme.BbdMono
import com.byebyedima.mobile.ui.theme.BbdTypography
import kotlinx.coroutines.delay

private val HOST_REGEX = Regex("^[A-Za-z0-9]([A-Za-z0-9.\\-]{1,60}[A-Za-z0-9])?$")

/**
 * Bottom-sheet connection manager. Pairing is automatic and requires no confirmation
 * on the PC: the phone verifies the PC's HMAC proof and pins its TLS certificate.
 */
@Composable
fun ConnectSheetContent(
    connState: ConnectionUiState,
    pairing: PairingUiState,
    discovery: DiscoveryUiState,
    onDismiss: () -> Unit,
    onScan: () -> Unit,
    onPair: (String, Int, DiscoveredPc?) -> Unit,
    onCancelPairing: () -> Unit,
    onReconnect: () -> Unit,
    onForget: () -> Unit,
    onFinishSuccess: () -> Unit,
) {
    LaunchedEffect(pairing) {
        if (pairing is PairingUiState.Success) {
            delay(1000)
            onFinishSuccess()
        }
    }
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .verticalScroll(rememberScrollState())
            .imePadding()
            .navigationBarsPadding()
            .padding(horizontal = 20.dp)
            .padding(bottom = 26.dp),
    ) {
        when (pairing) {
            is PairingUiState.Connecting -> AutoPairingView(state = pairing, onCancel = onCancelPairing)
            is PairingUiState.Success -> PairingSuccessView(pcName = pairing.pcName)
            else -> ConnectMainView(
                connState = connState,
                pairingError = (pairing as? PairingUiState.Error)?.message,
                discovery = discovery,
                onDismiss = onDismiss,
                onScan = onScan,
                onPair = onPair,
                onReconnect = onReconnect,
                onForget = onForget,
            )
        }
    }
}

@Composable
private fun ConnectMainView(
    connState: ConnectionUiState,
    pairingError: String?,
    discovery: DiscoveryUiState,
    onDismiss: () -> Unit,
    onScan: () -> Unit,
    onPair: (String, Int, DiscoveredPc?) -> Unit,
    onReconnect: () -> Unit,
    onForget: () -> Unit,
) {
    var host by rememberSaveable { mutableStateOf("") }
    var port by rememberSaveable { mutableStateOf("47822") }
    Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
        Text("Подключение", style = BbdTypography.headlineMedium.copy(fontSize = 30.sp, lineHeight = 34.sp), color = BbdColors.Ivory)
        Spacer(Modifier.weight(1f))
        IconCircleButton(icon = R.drawable.ic_close, contentDescription = "Закрыть", onClick = onDismiss)
    }
    Spacer(Modifier.height(6.dp))
    Row(verticalAlignment = Alignment.CenterVertically) {
        Icon(painterResource(R.drawable.ic_shield), contentDescription = null, tint = BbdColors.Mint, modifier = Modifier.size(14.dp))
        Spacer(Modifier.width(6.dp))
        Text("Автоподключение · подтверждение на ПК не нужно", style = BbdTypography.labelSmall, color = BbdColors.Muted)
    }
    Spacer(Modifier.height(14.dp))

    val hasActivePairing = connState.pcId != null && connState.host != null && !connState.authLost
    if (hasActivePairing) {
        PairedCard(connState = connState, onReconnect = onReconnect, onForget = onForget)
        Spacer(Modifier.height(10.dp))
        Text("Для другого ПК сначала нажмите «Забыть».", style = BbdTypography.labelSmall, color = BbdColors.Dim)
        Spacer(Modifier.height(6.dp))
    } else {
        if (connState.authLost) {
            InlineError("Подключите «${connState.pcName ?: "компьютер"}» заново.")
            Spacer(Modifier.height(12.dp))
        }
        if (pairingError != null) {
            InlineError(pairingError)
            Spacer(Modifier.height(12.dp))
        }

        // ---- Wi-Fi discovery -------------------------------------------------
        Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
            Text("В сети Wi-Fi", style = BbdTypography.titleMedium.copy(fontWeight = FontWeight.Bold), color = BbdColors.Ivory)
            Spacer(Modifier.weight(1f))
            if (discovery.scanning) {
                CircularProgressIndicator(color = BbdColors.Sky, strokeWidth = 2.dp, modifier = Modifier.size(14.dp))
                Spacer(Modifier.width(7.dp))
                Text("Поиск…", style = BbdTypography.labelMedium, color = BbdColors.Muted)
            } else {
                val interaction = remember { MutableInteractionSource() }
                Row(
                    modifier = Modifier
                        .clip(RoundedCornerShape(10.dp))
                        .clickable(interactionSource = interaction, indication = null) { onScan() }
                        .padding(horizontal = 8.dp, vertical = 6.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Icon(painterResource(R.drawable.ic_refresh), contentDescription = null, tint = BbdColors.Amber, modifier = Modifier.size(15.dp))
                    Spacer(Modifier.width(5.dp))
                    Text("Искать", style = BbdTypography.labelMedium.copy(fontWeight = FontWeight.SemiBold), color = BbdColors.Amber)
                }
            }
        }
        Spacer(Modifier.height(8.dp))
        when {
            discovery.scanning && discovery.results.isEmpty() -> ScanningCard()
            discovery.results.isNotEmpty() -> {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    discovery.results.forEach { pc ->
                        DiscoveredPcCard(pc = pc, onClick = { onPair(pc.host, pc.port, pc) })
                    }
                }
            }
            discovery.hasScanned -> {
                NightPanel(modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(18.dp)) {
                    Row(modifier = Modifier.padding(13.dp), verticalAlignment = Alignment.CenterVertically) {
                        Icon(painterResource(R.drawable.ic_wifi), contentDescription = null, tint = BbdColors.Muted, modifier = Modifier.size(19.dp))
                        Spacer(Modifier.width(10.dp))
                        Column {
                            Text("ПК не найден", style = BbdTypography.titleSmall, color = BbdColors.Ivory)
                            Text("Тот же Wi-Fi или введите IP вручную.", style = BbdTypography.labelSmall, color = BbdColors.Muted)
                        }
                    }
                }
            }
            else -> Unit
        }

        Spacer(Modifier.height(18.dp))

        // ---- Manual IP / port --------------------------------------------------
        Text("По IP", style = BbdTypography.titleMedium.copy(fontWeight = FontWeight.Bold), color = BbdColors.Ivory)
        Spacer(Modifier.height(8.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(9.dp), modifier = Modifier.fillMaxWidth()) {
            OutlinedTextField(
                value = host,
                onValueChange = { host = it.trim().take(63) },
                modifier = Modifier.weight(1.6f),
                label = { Text("IP-адрес") },
                placeholder = { Text("192.168.1.10") },
                singleLine = true,
                shape = RoundedCornerShape(15.dp),
                colors = bbdFieldColors(BbdColors.Sky),
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri, imeAction = ImeAction.Next),
            )
            OutlinedTextField(
                value = port,
                onValueChange = { value -> port = value.filter { it.isDigit() }.take(5) },
                modifier = Modifier.weight(1f),
                label = { Text("Порт") },
                singleLine = true,
                shape = RoundedCornerShape(15.dp),
                colors = bbdFieldColors(BbdColors.Sky),
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number, imeAction = ImeAction.Done),
            )
        }
        val hostValid = HOST_REGEX.matches(host) && host.isNotEmpty()
        val portInt = port.toIntOrNull()
        val portValid = portInt != null && portInt in 1..65535
        if (host.isNotBlank() && !hostValid) {
            Spacer(Modifier.height(5.dp))
            Text("Неверный адрес ПК", style = BbdTypography.labelSmall, color = BbdColors.Coral)
        } else if (port.isNotBlank() && !portValid) {
            Spacer(Modifier.height(5.dp))
            Text("Порт 1–65535", style = BbdTypography.labelSmall, color = BbdColors.Coral)
        }
        Spacer(Modifier.height(10.dp))
        GradientButton(
            text = "Подключить",
            onClick = { if (hostValid && portValid) onPair(host, portInt ?: 47822, null) },
            modifier = Modifier.fillMaxWidth(),
            gradient = BbdColors.GradFreeze,
            enabled = hostValid && portValid,
            icon = R.drawable.ic_wifi,
            height = 54.dp,
        )
    }

    Spacer(Modifier.height(16.dp))
    Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.Center) {
        Icon(painterResource(R.drawable.ic_shield), contentDescription = null, tint = BbdColors.Dim, modifier = Modifier.size(13.dp))
        Spacer(Modifier.width(6.dp))
        Text("TLS · ключ устройства · закреплённый сертификат", style = BbdTypography.labelSmall.copy(fontSize = 10.5.sp), color = BbdColors.Dim)
    }
}

@Composable
private fun PairedCard(connState: ConnectionUiState, onReconnect: () -> Unit, onForget: () -> Unit) {
    val dotColor = when (connState.status) {
        ConnectionStatus.CONNECTED -> BbdColors.Mint
        ConnectionStatus.CONNECTING -> BbdColors.Amber
        else -> BbdColors.Coral
    }
    val statusText = when (connState.status) {
        ConnectionStatus.CONNECTED -> "Подключено"
        ConnectionStatus.CONNECTING -> "Подключение…"
        else -> connState.lastError ?: "Нет связи"
    }
    NightPanel(modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(24.dp), accent = BbdColors.Sky) {
        Column(modifier = Modifier.padding(15.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                AccentIconTile(icon = R.drawable.ic_desktop, accent = BbdColors.Sky, size = 42.dp, iconSize = 21.dp)
                Spacer(Modifier.width(11.dp))
                Column(modifier = Modifier.weight(1f)) {
                    Text(connState.pcName ?: "Компьютер", style = BbdTypography.titleMedium, color = BbdColors.Ivory, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    Text(
                        text = "${connState.host ?: "?"}:${connState.port ?: 47822}" + (connState.pcVersion?.takeIf { it.isNotBlank() }?.let { " · v$it" } ?: ""),
                        style = BbdTypography.labelSmall.copy(fontFamily = BbdMono),
                        color = BbdColors.Muted,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                }
            }
            Spacer(Modifier.height(10.dp))
            Row(verticalAlignment = Alignment.CenterVertically) {
                StatusDot(color = dotColor, size = 6.dp, pulsing = connState.status != ConnectionStatus.CONNECTED)
                Spacer(Modifier.width(4.dp))
                Text(
                    statusText,
                    style = BbdTypography.labelMedium,
                    color = if (connState.status == ConnectionStatus.CONNECTED) BbdColors.Mint else BbdColors.Muted,
                    maxLines = 2,
                )
            }
            Spacer(Modifier.height(12.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(9.dp), modifier = Modifier.fillMaxWidth()) {
                GhostButton(
                    text = "Переподключить",
                    onClick = onReconnect,
                    modifier = Modifier.weight(1.3f),
                    icon = R.drawable.ic_refresh,
                    height = 46.dp,
                    enabled = connState.status != ConnectionStatus.CONNECTING,
                )
                GhostButton(
                    text = "Забыть",
                    onClick = onForget,
                    modifier = Modifier.weight(0.8f),
                    contentColor = BbdColors.Coral,
                    height = 46.dp,
                )
            }
        }
    }
}

@Composable
private fun ScanningCard() {
    val transition = rememberInfiniteTransition(label = "scan-radar")
    val wave by transition.animateFloat(
        initialValue = 0f,
        targetValue = 1f,
        animationSpec = infiniteRepeatable(tween(1600, easing = LinearEasing), RepeatMode.Restart),
        label = "radar-wave",
    )
    NightPanel(modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(20.dp), accent = BbdColors.Sky) {
        Row(modifier = Modifier.padding(horizontal = 14.dp, vertical = 12.dp), verticalAlignment = Alignment.CenterVertically) {
            Box(modifier = Modifier.size(40.dp), contentAlignment = Alignment.Center) {
                Canvas(Modifier.matchParentSize()) {
                    drawCircle(
                        color = BbdColors.Sky.copy(alpha = (1f - wave) * 0.45f),
                        radius = size.minDimension * (0.30f + 0.66f * wave),
                        style = Stroke(1.4.dp.toPx()),
                    )
                }
                Icon(painterResource(R.drawable.ic_wifi), contentDescription = null, tint = BbdColors.Sky, modifier = Modifier.size(19.dp))
            }
            Spacer(Modifier.width(10.dp))
            Column {
                Text("Ищем ПК в сети…", style = BbdTypography.titleSmall, color = BbdColors.Ivory)
                Text("UDP-поиск System32_cmd", style = BbdTypography.labelSmall.copy(fontFamily = BbdMono), color = BbdColors.Muted)
            }
        }
    }
}

@Composable
private fun DiscoveredPcCard(pc: DiscoveredPc, onClick: () -> Unit) {
    val interaction = remember { MutableInteractionSource() }
    NightPanel(
        modifier = Modifier.fillMaxWidth().bounceClick(interaction, onClick = onClick),
        shape = RoundedCornerShape(20.dp),
        accent = BbdColors.Sky,
    ) {
        Row(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 13.dp, vertical = 11.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            AccentIconTile(icon = R.drawable.ic_desktop, accent = BbdColors.Sky, size = 40.dp, iconSize = 20.dp)
            Spacer(Modifier.width(11.dp))
            Column(modifier = Modifier.weight(1f)) {
                Text(pc.name, style = BbdTypography.titleMedium, color = BbdColors.Ivory, maxLines = 1, overflow = TextOverflow.Ellipsis)
                Text(
                    text = "${pc.host}:${pc.port}" + (if (pc.version.isNotBlank()) " · v${pc.version}" else ""),
                    style = BbdTypography.labelSmall.copy(fontFamily = BbdMono),
                    color = BbdColors.Muted,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
            Icon(painterResource(R.drawable.ic_chevron), contentDescription = null, tint = BbdColors.Dim, modifier = Modifier.size(20.dp))
        }
    }
}

@Composable
private fun AutoPairingView(state: PairingUiState.Connecting, onCancel: () -> Unit) {
    val transition = rememberInfiniteTransition(label = "pairing")
    val spin by transition.animateFloat(
        initialValue = 0f,
        targetValue = 360f,
        animationSpec = infiniteRepeatable(tween(2600, easing = LinearEasing), RepeatMode.Restart),
        label = "pairing-spin",
    )
    Column(modifier = Modifier.fillMaxWidth().padding(vertical = 16.dp), horizontalAlignment = Alignment.CenterHorizontally) {
        Box(modifier = Modifier.size(96.dp), contentAlignment = Alignment.Center) {
            Canvas(Modifier.matchParentSize()) {
                val c = Offset(size.width / 2f, size.height / 2f)
                val r = size.minDimension * 0.44f
                drawCircle(BbdColors.Line, radius = r, center = c, style = Stroke(1.4.dp.toPx()))
                rotate(spin, pivot = c) {
                    drawArc(
                        color = BbdColors.Sky,
                        startAngle = -90f,
                        sweepAngle = 92f,
                        useCenter = false,
                        topLeft = Offset(c.x - r, c.y - r),
                        size = Size(r * 2, r * 2),
                        style = Stroke(width = 3.dp.toPx(), cap = StrokeCap.Round),
                    )
                }
            }
            AccentIconTile(icon = R.drawable.ic_shield, accent = BbdColors.Sky, size = 48.dp, iconSize = 24.dp)
        }
        Spacer(Modifier.height(14.dp))
        Text("Подключаем «${state.pcName}»", style = BbdTypography.titleLarge, color = BbdColors.Ivory, textAlign = TextAlign.Center)
        Spacer(Modifier.height(4.dp))
        Text("Проверяем ключ и сертификат ПК.", style = BbdTypography.bodySmall, color = BbdColors.Muted, textAlign = TextAlign.Center)
        Spacer(Modifier.height(8.dp))
        Row(verticalAlignment = Alignment.CenterVertically) {
            StatusDot(color = BbdColors.Sky, size = 6.dp, pulsing = true)
            Spacer(Modifier.width(4.dp))
            Text("${state.host}:${state.port}", style = BbdTypography.labelSmall.copy(fontFamily = BbdMono), color = BbdColors.Dim)
        }
        Spacer(Modifier.height(18.dp))
        GhostButton(text = "Отмена", onClick = onCancel, modifier = Modifier.fillMaxWidth())
    }
}

@Composable
private fun PairingSuccessView(pcName: String) {
    var shown by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) { shown = true }
    val scale by animateFloatAsState(if (shown) 1f else 0.6f, spring(dampingRatio = 0.55f, stiffness = 380f), label = "success-pop")
    val alpha by animateFloatAsState(if (shown) 1f else 0f, tween(220), label = "success-alpha")
    Column(
        modifier = Modifier.fillMaxWidth().padding(vertical = 26.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Box(
            modifier = Modifier
                .size(86.dp)
                .graphicsLayer { scaleX = scale; scaleY = scale; this.alpha = alpha }
                .clip(CircleShape)
                .background(Brush.verticalGradient(BbdColors.GradUpdate)),
            contentAlignment = Alignment.Center,
        ) {
            Icon(painterResource(R.drawable.ic_check), contentDescription = null, tint = BbdColors.Ink0, modifier = Modifier.size(40.dp))
        }
        Spacer(Modifier.height(16.dp))
        Text("ПК подключён", style = BbdTypography.headlineMedium.copy(fontSize = 30.sp), color = BbdColors.Ivory)
        Spacer(Modifier.height(4.dp))
        Text(pcName, style = BbdTypography.bodyMedium, color = BbdColors.Muted)
    }
}
