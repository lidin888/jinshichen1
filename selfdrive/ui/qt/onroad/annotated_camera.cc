
#include "selfdrive/ui/qt/onroad/annotated_camera.h"

#include <QPainter>
#include <QPen>
#include <QPointF>
#include <algorithm>
#include <cmath>

#include "common/swaglog.h"
#include "selfdrive/ui/qt/util.h"

// Window that shows camera view and variety of info drawn on top
AnnotatedCameraWidget::AnnotatedCameraWidget(VisionStreamType type,
                                             QWidget *parent)
    : fps_filter(UI_FREQ, 3, 1. / UI_FREQ),
      CameraWidget("camerad", type, parent) {
  pm = std::make_unique<PubMaster>(std::vector<const char *>{"uiDebug"});

  main_layout = new QVBoxLayout(this);
  main_layout->setMargin(UI_BORDER_SIZE);
  main_layout->setSpacing(0);

  main_layout = new QVBoxLayout(this);
  main_layout->setMargin(UI_BORDER_SIZE);
  main_layout->setSpacing(0);
}

void AnnotatedCameraWidget::updateState(const UIState &s) {
  // update engageability/experimental mode button
  // update engageability
}

void AnnotatedCameraWidget::initializeGL() {
  CameraWidget::initializeGL();
  qInfo() << "OpenGL version:"
          << QString((const char *)glGetString(GL_VERSION));
  qInfo() << "OpenGL vendor:" << QString((const char *)glGetString(GL_VENDOR));
  qInfo() << "OpenGL renderer:"
          << QString((const char *)glGetString(GL_RENDERER));
  qInfo() << "OpenGL language version:"
          << QString((const char *)glGetString(GL_SHADING_LANGUAGE_VERSION));

  prev_draw_t = millis_since_boot();
  setBackgroundColor(bg_colors[STATUS_DISENGAGED]);
}

mat4 AnnotatedCameraWidget::calcFrameMatrix() {
  // Project point at "infinity" to compute x and y offsets
  // to ensure this ends up in the middle of the screen
  // for narrow come and a little lower for wide cam.
  // TODO: use proper perspective transform?

  // Select intrinsic matrix and calibration based on camera type
  auto *s = uiState();
  bool wide_cam = active_stream_type == VISION_STREAM_WIDE_ROAD;
  const auto &intrinsic_matrix =
      wide_cam ? ECAM_INTRINSIC_MATRIX : FCAM_INTRINSIC_MATRIX;
  const auto &calibration =
      wide_cam ? s->scene.view_from_wide_calib : s->scene.view_from_calib;

  // Compute the calibration transformation matrix
  const auto calib_transform = intrinsic_matrix * calibration;

  float zoom = wide_cam ? 2.0 : 1.1;
  Eigen::Vector3f inf(1000., 0., 0.);
  auto Kep = calib_transform * inf;

  int w = width(), h = height();
  float center_x = intrinsic_matrix(0, 2);
  float center_y = intrinsic_matrix(1, 2);

  float max_x_offset = center_x * zoom - w / 2 - 5;
  float max_y_offset = center_y * zoom - h / 2 - 5;
  float x_offset = std::clamp<float>((Kep.x() / Kep.z() - center_x) * zoom,
                                     -max_x_offset, max_x_offset);
  float y_offset = std::clamp<float>((Kep.y() / Kep.z() - center_y) * zoom,
                                     -max_y_offset, max_y_offset);

  // Apply transformation such that video pixel coordinates match video
  // 1) Put (0, 0) in the middle of the video
  // 2) Apply same scaling as video
  // 3) Put (0, 0) in top left corner of video
  Eigen::Matrix3f video_transform =
      (Eigen::Matrix3f() << zoom, 0.0f, (w / 2 - x_offset) - (center_x * zoom),
       0.0f, zoom, (h / 2 - y_offset) - (center_y * zoom), 0.0f, 0.0f, 1.0f)
          .finished();

  model.setTransform(video_transform * calib_transform);

  float zx = zoom * 2 * center_x / w;
  float zy = zoom * 2 * center_y / h;
  return mat4{{
      zx,
      0.0,
      0.0,
      -x_offset / w * 2,
      0.0,
      zy,
      0.0,
      y_offset / h * 2,
      0.0,
      0.0,
      1.0,
      0.0,
      0.0,
      0.0,
      0.0,
      1.0,
  }};
}

void AnnotatedCameraWidget::paintGL() {
  UIState *s = uiState();
  SubMaster &sm = *(s->sm);
  const double start_draw_t = millis_since_boot();

  // draw camera frame
  {
    const VisionStreamType stream_type = getStreamType();
    const bool is_rear_overlay =
        stream_type == VISION_STREAM_LEFT || stream_type == VISION_STREAM_RIGHT;
    std::lock_guard lk(frame_lock);

    if (frames.empty()) {
      if (skip_frame_count > 0) {
        skip_frame_count--;
        qDebug() << "skipping frame, not ready";
        return;
      }
    } else {
      // skip drawing up to this many frames if we're
      // missing camera frames. this smooths out the
      // transitions from the narrow and wide cameras
      skip_frame_count = 5;
    }

    // Wide or narrow cam dependent on speed
    if (!is_rear_overlay) {
      bool has_wide_cam = available_streams.count(VISION_STREAM_WIDE_ROAD);
      if (has_wide_cam) {
        float v_ego = sm["carState"].getCarState().getVEgo();
        if ((v_ego < 10) || available_streams.size() == 1) {
          wide_cam_requested = true;
        } else if (v_ego > 15) {
          wide_cam_requested = false;
        }
        wide_cam_requested =
            wide_cam_requested &&
            sm["selfdriveState"].getSelfdriveState().getExperimentalMode();
      }
      CameraWidget::setStreamType(wide_cam_requested ? VISION_STREAM_WIDE_ROAD
                                                     : VISION_STREAM_ROAD);
    }
    CameraWidget::setFrameId(sm["modelV2"].getModelV2().getFrameId());
    CameraWidget::paintGL();
  }

  QPainter painter(this);
  painter.setRenderHint(QPainter::Antialiasing);
  painter.setPen(Qt::NoPen);

  const VisionStreamType current_stream = getStreamType();
  const bool showing_rear = current_stream == VISION_STREAM_LEFT ||
                            current_stream == VISION_STREAM_RIGHT;
  if (!showing_rear) {
    model.draw(painter, rect());
    bool hide_hud = s->scene.EOPUIHideHudSpeedKph > 0 &&
                    sm["carState"].getCarState().getVEgo() >
                        s->scene.EOPUIHideHudSpeedKph * 0.278;
    if (!hide_hud) {
      hud.updateState(*s);
      hud.draw(painter, rect());
    }
  }

  drawPlateOverlay(painter);

  double cur_draw_t = millis_since_boot();
  double dt = cur_draw_t - prev_draw_t;
  double fps = fps_filter.update(1. / dt * 1000);
  if (fps < 15) {
    LOGW("slow frame rate: %.2f fps", fps);
  }
  prev_draw_t = cur_draw_t;

  // publish debug msg
  MessageBuilder msg;
  auto m = msg.initEvent().initUiDebug();
  m.setDrawTimeMillis(cur_draw_t - start_draw_t);
  pm->send("uiDebug", msg);
}

void AnnotatedCameraWidget::showEvent(QShowEvent *event) {
  CameraWidget::showEvent(event);

  ui_update_params(uiState());
  prev_draw_t = millis_since_boot();
}

namespace {
constexpr float kPlateHeightMeters = 0.15f;
constexpr float kMinLabelYNorm = 0.05f;
constexpr float kMaxLabelYNorm = 0.95f;
constexpr float kFontBasePointSize = 11.0f;
constexpr float kFontScaleMin = 0.5f;
constexpr float kFontScaleMax = 1.3f;
} // namespace

void AnnotatedCameraWidget::drawPlateOverlay(QPainter &painter) {
  UIState *s = uiState();
  if (s == nullptr)
    return;
  const UIScene &scene = s->scene;
  if (!scene.eopPlateFeatureEnabled || !scene.eopPlateOverlayActive ||
      scene.eopPlateDetections.empty()) {
    return;
  }

  painter.save();
  QPen pen(QColor(0, 255, 0, 230));
  pen.setWidth(4);
  painter.setPen(pen);
  painter.setBrush(Qt::NoBrush);

  const QRect viewport = rect();
  const float width = viewport.width();
  const float height = viewport.height();

  for (const auto &det : scene.eopPlateDetections) {
    const float x1 = std::clamp(det.x1, 0.0f, 1.0f);
    const float y1 = std::clamp(det.y1, 0.0f, 1.0f);
    const float x2 = std::clamp(det.x2, 0.0f, 1.0f);
    const float y2 = std::clamp(det.y2, 0.0f, 1.0f);
    const float w = std::max(0.001f, x2 - x1);
    const float h = std::max(0.001f, y2 - y1);

    QRectF bbox(viewport.left() + x1 * width, viewport.top() + y1 * height,
                w * width, h * height);

    painter.drawRect(bbox);
    float frame_h = det.frame_height > 0 ? det.frame_height : 1.0f;
    float frame_w = det.frame_width > 0 ? det.frame_width : 1.0f;
    const float plate_height_norm = det.y2 - det.y1;
    const float plate_width_norm = det.x2 - det.x1;
    const float plate_height_pixels = plate_height_norm * frame_h;
    const float plate_width_pixels = plate_width_norm * frame_w;

    // Estimate roof-line offset using plate height ratio and apply windshield
    // bias
    const float roof_ratio = std::max(scene.eopPlateRoofRatio, 1.0f);
    const float windshield_bias =
        std::clamp(scene.eopPlateWindshieldBias, 0.0f, 0.2f);
    float offset_norm =
        (plate_height_pixels * roof_ratio) / frame_h + windshield_bias;
    offset_norm = std::min(offset_norm, 0.5f);
    float label_y_norm =
        std::clamp(det.y1 - offset_norm, kMinLabelYNorm, kMaxLabelYNorm);
    float label_x_norm = std::clamp((det.x1 + det.x2) * 0.5f, 0.0f, 1.0f);
    QPointF label_center(label_x_norm * width, label_y_norm * height);

    // Scale font relative to apparent plate width
    float width_ratio = plate_width_pixels / frame_w;
    const float font_scale_multiplier =
        std::clamp(scene.eopPlateFontScale, 0.5f, 2.0f);
    float font_scale = std::clamp(width_ratio * 4.0f * font_scale_multiplier,
                                  kFontScaleMin, kFontScaleMax);
    QFont font = painter.font();
    font.setPointSizeF(kFontBasePointSize * font_scale);
    painter.setFont(font);

    QString label =
        QString::number(det.confidence * 100.0f, 'f', 0) + QStringLiteral("%");
    QFontMetrics fm(font);
    const int text_width = fm.horizontalAdvance(label);
    const int text_height = fm.height();
    const int padding = 6;
    QRect text_rect(label_center.x() - text_width / 2 - padding,
                    label_center.y() - text_height - padding,
                    text_width + padding * 2, text_height + padding);
    painter.fillRect(text_rect, QColor(0, 0, 0, 160));
    painter.drawText(text_rect, Qt::AlignCenter, label);
  }

  painter.restore();
}
