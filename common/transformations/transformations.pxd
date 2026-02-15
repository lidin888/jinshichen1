from libcpp.vector cimport vector
cimport numpy as np

cdef euler_states_from_quaternion(np.ndarray q, vector[float] euler_states)
cdef euler_from_quaternion(np.ndarray q)

cpdef np.ndarray euler2quat(np.ndarray euler)
cpdef np.ndarray quat2euler(np.ndarray quat)
cpdef np.ndarray euler2rot(np.ndarray euler)
cpdef np.ndarray rot2euler(np.ndarray rot)
cpdef np.ndarray rot2quat(np.ndarray rot)
cpdef np.ndarray quat2rot(np.ndarray quat)

cpdef np.ndarray roll_matrix(float roll)
cpdef np.ndarray pitch_matrix(float pitch)
cpdef np.ndarray yaw_matrix(float yaw)

cpdef np.ndarray ecef_from_geodetic(np.ndarray geodetic)
cpdef np.ndarray geodetic_from_ecef(np.ndarray ecef)
cpdef np.ndarray ned_from_ecef(np.ndarray ecef, np.ndarray geodetic_ref)
cpdef np.ndarray ecef_from_ned(np.ndarray ned, np.ndarray geodetic_ref)

cpdef np.ndarray geodetic_from_ned(np.ndarray ned, np.ndarray geodetic_ref)
cpdef np.ndarray ned_from_geodetic(np.ndarray geodetic, np.ndarray geodetic_ref)

cpdef np.ndarray rot_from_quat(np.ndarray quat)
cpdef np.ndarray quat_from_rot(np.ndarray rot)

cpdef np.ndarray quat_from_angle_axis(float angle, np.ndarray axis)
cpdef np.ndarray quat_product(np.ndarray q1, np.ndarray q2)
cpdef np.ndarray quat_conjugate(np.ndarray q)
cpdef np.ndarray quat_rotate_vector(np.ndarray q, np.ndarray v)
cpdef np.ndarray quat_unroll(np.ndarray q_in)
cpdef np.ndarray quat_from_euler(np.ndarray euler)
cpdef np.ndarray euler_from_quat(np.ndarray quat)

cpdef np.ndarray transform_orientation(np.ndarray orientation_in, np.ndarray device_from_calib)
cpdef np.ndarray transform_pointing(np.ndarray orientation_in, np.ndarray device_from_calib)
