extends SceneTree

const OUTPUT_PATH := "res://scenes/world/great_meadow/grass_clump.tres"
const SHADER_PATH := "res://scripts/world/meadow_grass.gdshader"


func _initialize() -> void:
	var surface := SurfaceTool.new()
	surface.begin(Mesh.PRIMITIVE_TRIANGLES)
	var colors := [
		Color(0.34, 0.46, 0.19), Color(0.45, 0.51, 0.24),
		Color(0.27, 0.41, 0.17), Color(0.50, 0.52, 0.26),
		Color(0.31, 0.43, 0.16), Color(0.42, 0.49, 0.21),
		Color(0.25, 0.38, 0.15), Color(0.47, 0.53, 0.24),
		Color(0.36, 0.47, 0.18)
	]
	for blade in range(colors.size()):
		var angle := float(blade) * 2.399963
		var outward := Vector3(cos(angle), 0.0, sin(angle))
		var sideways := Vector3(-outward.z, 0.0, outward.x)
		var base := outward * (0.025 + float((blade * 3) % 5) * 0.035)
		var height := 0.42 + float((blade * 7) % 9) * 0.045
		var lean := 0.13 + float((blade * 5) % 6) * 0.035
		var middle := base + Vector3.UP * height * 0.56 + outward * lean * 0.35
		var tip := base + Vector3.UP * height + outward * lean + sideways * 0.025 * sin(angle)
		var base_half_width := 0.025 + float(blade % 3) * 0.008
		var middle_half_width := 0.075 + float((blade * 2) % 5) * 0.012
		var tip_half_width := 0.022 + float(blade % 4) * 0.008
		var base_left := base - sideways * base_half_width
		var base_right := base + sideways * base_half_width
		var middle_left := middle - sideways * middle_half_width
		var middle_right := middle + sideways * middle_half_width
		var tip_left := tip - sideways * tip_half_width - Vector3.UP * 0.025
		var tip_right := tip + sideways * tip_half_width
		var color: Color = colors[blade]
		_add_triangle(surface, base_left, base_right, middle_left, color.darkened(0.25), color.darkened(0.18), color)
		_add_triangle(surface, base_right, middle_right, middle_left, color.darkened(0.18), color.lightened(0.05), color)
		_add_triangle(surface, middle_left, middle_right, tip_left, color, color.lightened(0.05), color.lightened(0.10))
		_add_triangle(surface, middle_right, tip_right, tip_left, color.lightened(0.05), color.lightened(0.13), color.lightened(0.10))
	surface.generate_normals()
	var mesh := surface.commit()
	var material := ShaderMaterial.new()
	material.shader = load(SHADER_PATH)
	mesh.surface_set_material(0, material)
	var result := ResourceSaver.save(mesh, OUTPUT_PATH)
	if result != OK:
		push_error("Could not save meadow grass mesh: %s" % error_string(result))
	quit(0 if result == OK else 1)


func _add_triangle(surface: SurfaceTool, first: Vector3, second: Vector3, third: Vector3, first_color: Color, second_color: Color, third_color: Color) -> void:
	for vertex in [[first, first_color], [second, second_color], [third, third_color]]:
		surface.set_color(vertex[1])
		surface.add_vertex(vertex[0])
