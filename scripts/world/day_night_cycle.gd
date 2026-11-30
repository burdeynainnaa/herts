extends WorldEnvironment

const DAY_HOURS := 24.0
const UPDATE_INTERVAL := 0.2
const SKY_KEYFRAMES := [
	[0.0, Vector3(0.008, 0.013, 0.035), Vector3(0.025, 0.035, 0.065), Color(0.25, 0.31, 0.46), 0.15, Color(0.08, 0.11, 0.18), Color(0.75, 0.82, 1.0), 0.0, 0.0, 1.0],
	[4.5, Vector3(0.015, 0.022, 0.045), Vector3(0.045, 0.055, 0.08), Color(0.29, 0.34, 0.44), 0.18, Color(0.12, 0.14, 0.19), Color(0.75, 0.82, 1.0), 0.0, 0.0, 1.0],
	[5.5, Vector3(0.16, 0.19, 0.23), Vector3(0.26, 0.28, 0.30), Color(0.46, 0.49, 0.52), 0.28, Color(0.31, 0.33, 0.35), Color(1.0, 0.82, 0.67), 0.35, 0.0, 0.08],
	[6.25, Vector3(0.23, 0.29, 0.35), Vector3(0.40, 0.43, 0.45), Color(0.57, 0.58, 0.57), 0.34, Color(0.44, 0.43, 0.41), Color(1.0, 0.82, 0.68), 0.8, 0.0, 0.0],
	[8.0, Vector3(0.09, 0.25, 0.55), Vector3(0.30, 0.50, 0.73), Color(0.68, 0.71, 0.74), 0.37, Color(0.55, 0.63, 0.67), Color(1.0, 0.94, 0.83), 1.05, 0.0, 0.0],
	[12.0, Vector3(0.045, 0.19, 0.55), Vector3(0.20, 0.43, 0.73), Color(0.70, 0.74, 0.79), 0.39, Color(0.55, 0.65, 0.70), Color(1.0, 0.97, 0.88), 1.1, 0.0, 0.0],
	[16.0, Vector3(0.08, 0.24, 0.53), Vector3(0.30, 0.49, 0.70), Color(0.68, 0.68, 0.65), 0.38, Color(0.55, 0.57, 0.55), Color(1.0, 0.89, 0.75), 1.1, 0.0, 0.0],
	[17.5, Vector3(0.17, 0.23, 0.35), Vector3(0.49, 0.32, 0.24), Color(0.52, 0.48, 0.45), 0.38, Color(0.49, 0.31, 0.26), Color(1.0, 0.66, 0.43), 1.25, 0.55, 0.0],
	[18.25, Vector3(0.085, 0.09, 0.16), Vector3(0.30, 0.16, 0.14), Color(0.42, 0.38, 0.42), 0.27, Color(0.32, 0.22, 0.23), Color(1.0, 0.57, 0.35), 0.8, 0.5, 0.08],
	[19.25, Vector3(0.012, 0.019, 0.045), Vector3(0.045, 0.055, 0.08), Color(0.29, 0.34, 0.45), 0.18, Color(0.12, 0.14, 0.20), Color(0.75, 0.82, 1.0), 0.0, 0.0, 0.85],
	[20.0, Vector3(0.008, 0.013, 0.035), Vector3(0.025, 0.035, 0.065), Color(0.25, 0.31, 0.46), 0.15, Color(0.08, 0.11, 0.18), Color(0.75, 0.82, 1.0), 0.0, 0.0, 1.0],
	[24.0, Vector3(0.008, 0.013, 0.035), Vector3(0.025, 0.035, 0.065), Color(0.25, 0.31, 0.46), 0.15, Color(0.08, 0.11, 0.18), Color(0.75, 0.82, 1.0), 0.0, 0.0, 1.0],
]

@export_range(0.0, 24.0, 0.1) var start_hour := 17.5
@export_range(1.0, 86400.0, 1.0) var day_length_seconds := 1440.0

var time_of_day := 17.5
var _elapsed := 0.0
var _sky_material: ShaderMaterial

@onready var _sun := get_node_or_null("../Sun") as DirectionalLight3D
@onready var _moon := $Moon as DirectionalLight3D


func _ready() -> void:
	environment = environment.duplicate(true)
	_sky_material = environment.sky.sky_material as ShaderMaterial
	set_time_of_day(start_hour)


func _process(delta: float) -> void:
	_elapsed += delta
	if _elapsed < UPDATE_INTERVAL:
		return
	time_of_day = fposmod(time_of_day + _elapsed * DAY_HOURS / day_length_seconds, DAY_HOURS)
	_elapsed = 0.0
	_apply_cycle()


func set_time_of_day(hour: float) -> void:
	time_of_day = fposmod(hour, DAY_HOURS)
	_elapsed = 0.0
	_apply_cycle()


func _apply_cycle() -> void:
	var first: Array = SKY_KEYFRAMES[0]
	var second: Array = SKY_KEYFRAMES[1]
	for index in range(1, SKY_KEYFRAMES.size()):
		second = SKY_KEYFRAMES[index]
		if time_of_day <= second[0]:
			first = SKY_KEYFRAMES[index - 1]
			break
	var blend: float = smoothstep(first[0], second[0], time_of_day)
	var angle := (time_of_day - 6.0) * PI / 12.0
	var sunset_axis := Vector3(sin(deg_to_rad(8.0)), 0.0, -cos(deg_to_rad(8.0)))
	var tilted_up := (Vector3.UP * 0.95 + Vector3(-sunset_axis.z, 0.0, sunset_axis.x) * 0.31).normalized()
	var sun_direction := (-cos(angle) * sunset_axis + sin(angle) * tilted_up).normalized()
	var moon_direction := -sun_direction
	var stars: float = lerpf(first[9], second[9], blend)

	_sky_material.set_shader_parameter("sky_zenith", first[1].lerp(second[1], blend))
	_sky_material.set_shader_parameter("sky_horizon", first[2].lerp(second[2], blend))
	_sky_material.set_shader_parameter("sunset_strength", lerpf(first[8], second[8], blend))
	_sky_material.set_shader_parameter("sun_direction", sun_direction)
	_sky_material.set_shader_parameter("moon_direction", moon_direction)
	_sky_material.set_shader_parameter("sun_visibility", smoothstep(-0.015, 0.045, sun_direction.y))
	_sky_material.set_shader_parameter("moon_visibility", stars * smoothstep(-0.015, 0.08, moon_direction.y))
	_sky_material.set_shader_parameter("stars_strength", stars)

	environment.ambient_light_color = first[3].lerp(second[3], blend)
	environment.ambient_light_energy = lerpf(first[4], second[4], blend)
	environment.fog_light_color = first[5].lerp(second[5], blend)
	if _sun:
		_sun.look_at(_sun.global_position - sun_direction, Vector3.UP)
		_sun.light_color = first[6].lerp(second[6], blend)
		_sun.light_energy = lerpf(first[7], second[7], blend) * smoothstep(-0.015, 0.08, sun_direction.y)
	_moon.look_at(_moon.global_position - moon_direction, Vector3.UP)
	_moon.light_energy = 0.22 * stars * smoothstep(-0.015, 0.08, moon_direction.y)
